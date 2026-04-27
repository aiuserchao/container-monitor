#!/usr/bin/env python3
"""
Container Log Monitor
- Monitors Docker container logs for errors
- Detects system reboots
- Stores logs locally (30 days retention)
- Web dashboard for viewing logs
"""

import os
import sys
import json
import time
import logging
import threading
from datetime import datetime, timedelta
from pathlib import Path
from functools import wraps

import docker
from flask import Flask, jsonify, request, render_template_string, abort

# ============ Configuration ============
LOG_DIR = Path("/app/logs")
LOG_RETENTION_DAYS = 30
LOG_FILE_MAX_LINES = 10000
UPDATE_INTERVAL = 5  # seconds

# Ensure log directory exists
LOG_DIR.mkdir(parents=True, exist_ok=True)

# ============ Flask App ============
app = Flask(__name__)
docker_client = docker.from_env()

# In-memory cache for latest logs (refreshed periodically)
logs_cache = {}
cache_lock = threading.Lock()
last_reboot_check = None

# ============ Logging Setup ============
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ============ Helper Functions ============

def get_uptime_days():
    """Get system uptime in days"""
    try:
        with open('/proc/uptime', 'r') as f:
            uptime_seconds = float(f.read().split()[0])
        return uptime_seconds / 86400
    except:
        return 0

def check_reboot():
    """Check if system was rebooted since last check"""
    global last_reboot_check
    
    # Get current uptime
    uptime_key = f"{get_uptime_days():.2f}"
    
    if last_reboot_check is None:
        last_reboot_check = uptime_key
        return False
    
    if uptime_key < last_reboot_check:
        # System rebooted!
        last_reboot_check = uptime_key
        log_event("SYSTEM", "REBOOT", f"System rebooted. Uptime was {last_reboot_check} days, now reset.")
        return True
    
    last_reboot_check = uptime_key
    return False

def log_event(container, level, message):
    """Log an event to file"""
    timestamp = datetime.now().isoformat()
    log_entry = {
        "timestamp": timestamp,
        "container": container,
        "level": level,
        "message": message
    }
    
    log_file = LOG_DIR / f"{container}.json"
    
    # Read existing logs
    logs = []
    if log_file.exists():
        try:
            with open(log_file, 'r') as f:
                logs = json.load(f)
        except:
            logs = []
    
    # Add new entry
    logs.append(log_entry)
    
    # Keep only last LOG_FILE_MAX_LINES
    if len(logs) > LOG_FILE_MAX_LINES:
        logs = logs[-LOG_FILE_MAX_LINES:]
    
    # Write back
    with open(log_file, 'w') as f:
        json.dump(logs, f, indent=2)
    
    return log_entry

def get_all_containers():
    """Get all Docker containers"""
    try:
        containers = docker_client.containers.list(all=True)
        return containers
    except Exception as e:
        logger.error(f"Failed to list containers: {e}")
        return []

def get_container_logs(container, since=None, tail=100):
    """Get logs from a specific container"""
    try:
        logs = container.logs(
            stdout=True,
            stderr=True,
            since=since,
            tail=tail,
            timestamps=True
        )
        return logs.decode('utf-8', errors='ignore')
    except Exception as e:
        logger.error(f"Failed to get logs for {container.name}: {e}")
        return ""

def parse_log_line(line):
    """Parse Docker log line and extract relevant info"""
    # Docker log format: timestamp message
    parts = line.split(' ', 1)
    if len(parts) < 2:
        return None
    
    timestamp = parts[0]
    message = parts[1].strip()
    
    return {
        "timestamp": timestamp,
        "message": message
    }

def is_error_message(message):
    """Check if message contains error indicators"""
    message_lower = message.lower()
    
    error_keywords = [
        'error', 'exception', 'failed', 'fatal', 'critical',
        'crash', 'panic', 'abort', 'sigterm', 'sigkill',
        'segfault', 'core dump', 'out of memory', 'oom',
        'connection refused', 'connection reset', 'timeout',
        'permission denied', 'no such file', 'not found',
        'cannot start', 'unable to', 'invalid'
    ]
    
    for keyword in error_keywords:
        if keyword in message_lower:
            return True
    
    return False

def clean_old_logs():
    """Remove logs older than retention period"""
    cutoff = datetime.now() - timedelta(days=LOG_RETENTION_DAYS)
    
    for log_file in LOG_DIR.glob("*.json"):
        try:
            # Check file modification time
            mtime = datetime.fromtimestamp(log_file.stat().st_mtime)
            if mtime < cutoff:
                log_file.unlink()
                logger.info(f"Deleted old log file: {log_file.name}")
        except Exception as e:
            logger.error(f"Failed to clean {log_file}: {e}")

# ============ Log Monitoring Thread ============

def monitor_logs():
    """Background thread to monitor container logs"""
    logger.info("Log monitor thread started")
    
    last_check_time = None
    
    while True:
        try:
            # Check for reboot
            check_reboot()
            
            # Get all running containers
            containers = get_all_containers()
            
            for container in containers:
                try:
                    # Get recent logs since last check
                    since = last_check_time
                    
                    logs_text = get_container_logs(container, since=since, tail=200)
                    
                    if not logs_text:
                        continue
                    
                    # Process each line
                    for line in logs_text.split('\n'):
                        if not line.strip():
                            continue
                        
                        parsed = parse_log_line(line)
                        if parsed and is_error_message(parsed['message']):
                            log_event(
                                container.name,
                                "ERROR",
                                parsed['message']
                            )
                            
                            # Update cache
                            with cache_lock:
                                if container.name not in logs_cache:
                                    logs_cache[container.name] = []
                                logs_cache[container.name].insert(0, {
                                    "timestamp": parsed['timestamp'],
                                    "level": "ERROR",
                                    "message": parsed['message']
                                })
                                # Keep only last 100 in cache
                                logs_cache[container.name] = logs_cache[container.name][:100]
                
                except Exception as e:
                    logger.error(f"Error monitoring {container.name}: {e}")
            
            # Update last check time
            last_check_time = datetime.now()
            
            # Clean old logs periodically (every 6 hours)
            if int(time.time()) % 21600 == 0:
                clean_old_logs()
            
            time.sleep(UPDATE_INTERVAL)
            
        except Exception as e:
            logger.error(f"Monitor thread error: {e}")
            time.sleep(10)

# ============ API Routes ============

@app.route('/')
def index():
    """Main dashboard"""
    containers = get_all_containers()
    
    container_list = []
    for c in containers:
        container_list.append({
            "name": c.name,
            "status": c.status,
            "image": c.image.tags[0] if c.image.tags else "unknown",
            "created": c.attrs.get('Created', 'unknown')
        })
    
    # Get system info
    system_info = {
        "uptime_days": f"{get_uptime_days():.2f}",
        "total_containers": len(containers),
        "running_containers": len([c for c in containers if c.status == 'running'])
    }
    
    return render_template_string(HTML_TEMPLATE, 
        containers=container_list,
        system_info=system_info,
        logs_cache=logs_cache
    )

@app.route('/api/containers')
def api_containers():
    """Get all containers with status"""
    containers = get_all_containers()
    return jsonify([{
        "name": c.name,
        "status": c.status,
        "image": str(c.image.tags[0]) if c.image.tags else "unknown"
    } for c in containers])

@app.route('/api/logs/<container_name>')
def api_logs(container_name):
    """Get logs for a specific container"""
    log_file = LOG_DIR / f"{container_name}.json"
    
    if log_file.exists():
        with open(log_file, 'r') as f:
            logs = json.load(f)
        
        # Filter by time (last 30 days)
        cutoff = datetime.now() - timedelta(days=LOG_RETENTION_DAYS)
        filtered_logs = []
        
        for log in logs:
            try:
                log_time = datetime.fromisoformat(log['timestamp'])
                if log_time >= cutoff:
                    filtered_logs.append(log)
            except:
                filtered_logs.append(log)
        
        return jsonify(filtered_logs[::-1])  # newest first
    
    return jsonify([])

@app.route('/api/logs/<container_name>/latest')
def api_logs_latest(container_name):
    """Get latest N logs for a container"""
    n = request.args.get('n', 50, type=int)
    
    log_file = LOG_DIR / f"{container_name}.json"
    
    if log_file.exists():
        with open(log_file, 'r') as f:
            logs = json.load(f)
        
        return jsonify(logs[-n:][::-1])  # newest first
    
    return jsonify([])

@app.route('/api/status')
def api_status():
    """Get overall system and monitoring status"""
    containers = get_all_containers()
    running = [c for c in containers if c.status == 'running']
    
    # Count total error logs
    total_errors = 0
    for log_file in LOG_DIR.glob("*.json"):
        try:
            with open(log_file, 'r') as f:
                logs = json.load(f)
                total_errors += len(logs)
        except:
            pass
    
    return jsonify({
        "uptime_days": f"{get_uptime_days():.2f}",
        "total_containers": len(containers),
        "running_containers": len(running),
        "total_error_logs": total_errors,
        "retention_days": LOG_RETENTION_DAYS,
        "log_directory": str(LOG_DIR)
    })

@app.route('/health')
def health():
    """Health check endpoint"""
    return jsonify({"status": "ok", "timestamp": datetime.now().isoformat()})

# ============ HTML Template ============

HTML_TEMPLATE = '''
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Container Monitor</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'Segoe UI', Tahoma, sans-serif;
            background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
            color: white;
            min-height: 100vh;
            padding: 20px;
        }
        h1 { color: #00ff88; text-align: center; margin-bottom: 10px; }
        h2 { color: #00ff88; margin: 20px 0 10px; }
        
        .system-info {
            display: flex;
            justify-content: center;
            gap: 30px;
            margin-bottom: 30px;
            flex-wrap: wrap;
        }
        .info-card {
            background: rgba(0,255,136,0.1);
            border: 2px solid #00ff88;
            border-radius: 15px;
            padding: 15px 25px;
            text-align: center;
        }
        .info-card .value { font-size: 2em; color: #00ff88; font-weight: bold; }
        .info-card .label { color: #aaa; font-size: 0.9em; }
        
        .container-grid {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(350px, 1fr));
            gap: 20px;
        }
        
        .container-card {
            background: rgba(255,255,255,0.05);
            border-radius: 15px;
            padding: 20px;
            border: 2px solid rgba(255,255,255,0.1);
        }
        
        .container-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 15px;
        }
        
        .container-name {
            font-size: 1.3em;
            font-weight: bold;
            color: #00ff88;
        }
        
        .status {
            padding: 5px 15px;
            border-radius: 20px;
            font-size: 0.85em;
        }
        
        .status.running { background: #00ff88; color: #000; }
        .status.exited { background: #ff4444; color: #fff; }
        .status.paused { background: #ffaa00; color: #000; }
        .status.other { background: #666; color: #fff; }
        
        .logs-container {
            max-height: 300px;
            overflow-y: auto;
            background: rgba(0,0,0,0.3);
            border-radius: 10px;
            padding: 10px;
        }
        
        .log-entry {
            padding: 8px;
            margin: 5px 0;
            background: rgba(255,0,0,0.1);
            border-left: 3px solid #ff4444;
            border-radius: 5px;
            font-family: monospace;
            font-size: 0.85em;
        }
        
        .log-time { color: #888; margin-right: 10px; }
        .log-msg { color: #fff; }
        
        .no-logs { color: #666; text-align: center; padding: 20px; }
        
        .refresh-btn {
            background: #00ff88;
            color: #000;
            border: none;
            padding: 10px 20px;
            border-radius: 10px;
            cursor: pointer;
            font-weight: bold;
            margin: 20px auto;
            display: block;
        }
        
        .refresh-btn:hover { background: #00cc6a; }
        
        ::-webkit-scrollbar { width: 8px; }
        ::-webkit-scrollbar-track { background: #1a1a2e; }
        ::-webkit-scrollbar-thumb { background: #00ff88; border-radius: 4px; }
    </style>
</head>
<body>
    <h1>🖥️ Container Monitor</h1>
    
    <div class="system-info">
        <div class="info-card">
            <div class="value">{{ system_info.uptime_days }}</div>
            <div class="label">Uptime (days)</div>
        </div>
        <div class="info-card">
            <div class="value">{{ system_info.total_containers }}</div>
            <div class="label">Total Containers</div>
        </div>
        <div class="info-card">
            <div class="value">{{ system_info.running_containers }}</div>
            <div class="label">Running</div>
        </div>
        <div class="info-card">
            <div class="value">{{ logs_cache|length }}</div>
            <div class="label">Containers with Errors</div>
        </div>
    </div>
    
    <button class="refresh-btn" onclick="location.reload()">🔄 Refresh</button>
    
    <h2>📦 Containers</h2>
    <div class="container-grid">
        {% for container in containers %}
        <div class="container-card">
            <div class="container-header">
                <span class="container-name">{{ container.name }}</span>
                <span class="status {{ container.status }}">{{ container.status }}</span>
            </div>
            <div style="color:#666; font-size:0.8em; margin-bottom:10px;">
                {{ container.image }}
            </div>
            <div class="logs-container" id="logs-{{ loop.index }}">
                {% if logs_cache.get(container.name) %}
                    {% for log in logs_cache[container.name][:10] %}
                    <div class="log-entry">
                        <span class="log-time">{{ log.timestamp[:19] }}</span>
                        <span class="log-msg">{{ log.message[:100] }}{% if log.message|length > 100 %}...{% endif %}</span>
                    </div>
                    {% endfor %}
                {% else %}
                    <div class="no-logs">No error logs</div>
                {% endif %}
            </div>
        </div>
        {% endfor %}
    </div>
    
    <script>
        // Auto refresh every 30 seconds
        setTimeout(() => location.reload(), 30000);
    </script>
</body>
</html>
'''

# ============ Main ============

if __name__ == '__main__':
    # Start log monitor thread
    monitor_thread = threading.Thread(target=monitor_logs, daemon=True)
    monitor_thread.start()
    logger.info("Starting Container Monitor on port 5000")
    
    # Run Flask app
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)