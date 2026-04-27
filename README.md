# 🖥️ Container Monitor

A Docker container log monitoring tool with web dashboard. Monitors all containers on your system for errors and keeps 30-day log history.

![License](https://img.shields.io/badge/license-MIT-blue.svg)
![Docker](https://img.shields.io/badge/docker-ready-2496ed.svg)
![Python](https://img.shields.io/badge/python-3.11+-green.svg)

---

## ✨ Features

| Feature | Description |
|---------|-------------|
| 📊 **Web Dashboard** | Beautiful UI showing all containers and their error logs |
| 🔍 **Smart Filtering** | Captures only error/fault logs (not all logs) |
| 📅 **30-Day Retention** | Automatic cleanup of old logs |
| 🔄 **Reboot Detection** | Logs system restarts automatically |
| 📱 **API Access** | REST API for programmatic access |
| 🔒 **Private by Default** | All logs stored locally on your system |

---

## 🚀 Quick Start

### Prerequisites

- Docker installed on your system
- Docker Compose v2+
- Access to Docker socket (`/var/run/docker.sock`)

### 1. Clone the Repository

```bash
git clone https://github.com/aiuserchao/container-monitor.git
cd container-monitor
```

### 2. Deploy with Docker Compose

```bash
# Build and start the container
docker-compose up -d

# Verify it's running
docker ps | grep container-monitor
```

### 3. Access the Dashboard

Open your browser and go to:

```
http://YOUR_SERVER_IP:5000
```

---

## 📖 Detailed Setup

### Step 1: Install Docker

If Docker is not installed, follow the [official guide](https://docs.docker.com/get-docker/):

```bash
# For Ubuntu/Debian
sudo apt update
sudo apt install docker.io docker-compose-v2

# For Raspberry Pi / ARM
sudo apt install docker.io docker-compose
```

### Step 2: Verify Docker Access

```bash
# Check Docker is running
docker version

# Verify socket exists
ls -la /var/run/docker.sock
```

### Step 3: Configure and Start

```bash
# Clone the repository
git clone https://github.com/aiuserchao/container-monitor.git
cd container-monitor

# Create logs directory
mkdir -p logs
chmod 755 logs

# Start the monitor
docker-compose up -d

# Check logs
docker logs -f container-monitor
```

### Step 4: Access Web UI

| Service | URL |
|---------|-----|
| **Dashboard** | `http://localhost:5000` |
| **API Endpoint** | `http://localhost:5000/api/status` |
| **Health Check** | `http://localhost:5000/health` |

---

## 🔧 Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `TZ` | `America/New_York` | Timezone for timestamps |
| `LOG_RETENTION_DAYS` | `30` | Days to keep logs |
| `UPDATE_INTERVAL` | `5` | Seconds between log checks |

### Modify in `docker-compose.yml`:

```yaml
environment:
  - TZ=Asia/Shanghai        # Change timezone
  - LOG_RETENTION_DAYS=60   # Keep logs 60 days
  - UPDATE_INTERVAL=10      # Check every 10 seconds
```

---

## 📁 Log Files

Logs are stored in JSON format in the `./logs` directory:

```
logs/
├── container-monitor.json   # Monitor's own logs
├── openclaw.json           # OpenClaw container errors
├── nginx.json              # Nginx container errors
└── your-app.json           # Any other container
```

### Log Entry Format

```json
{
  "timestamp": "2026-04-27T10:30:45.123456",
  "container": "openclaw",
  "level": "ERROR",
  "message": "Connection refused to database"
}
```

### Access Logs via API

```bash
# Get all logs for a container
curl http://localhost:5000/api/logs/openclaw

# Get latest 20 logs
curl http://localhost:5000/api/logs/openclaw/latest?n=20

# Get system status
curl http://localhost:5000/api/status
```

---

## 🎯 Error Keywords Monitored

The monitor captures logs containing these keywords:

| Category | Keywords |
|----------|----------|
| **Fatal Errors** | `error`, `exception`, `fatal`, `critical`, `crash`, `panic` |
| **System Issues** | `abort`, `sigterm`, `sigkill`, `segfault`, `core dump` |
| **Memory Issues** | `out of memory`, `oom`, `memory limit` |
| **Network Issues** | `connection refused`, `connection reset`, `timeout` |
| **File Issues** | `permission denied`, `no such file`, `not found` |
| **Startup Issues** | `cannot start`, `unable to`, `invalid`, `failed to` |

---

## 🔨 Management Commands

```bash
# View status
docker ps | grep container-monitor

# View real-time logs
docker logs -f container-monitor

# Restart the service
docker-compose restart

# Stop the service
docker-compose down

# Update to latest version
git pull
docker-compose up -d --force-recreate

# Check disk usage of logs
du -sh logs/

# Manually clean old logs
docker exec container-monitor python app.py  # Triggers cleanup
```

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    Your Server                          │
│                                                         │
│  ┌─────────────────────────────────────────────────┐   │
│  │        container-monitor (Docker Container)      │   │
│  │                                                 │   │
│  │   ┌─────────────┐    ┌────────────────────┐    │   │
│  │   │  Flask UI   │    │   Log Monitor      │    │   │
│  │   │  Port 5000  │    │   (Background)     │    │   │
│  │   └──────┬──────┘    └─────────┬──────────┘    │   │
│  │          │                     │               │   │
│  │          ▼                     ▼               │   │
│  │   ┌────────────────────────────────────────┐   │   │
│  │   │          JSON Log Storage              │   │   │
│  │   │          /app/logs/*.json              │   │   │
│  │   └────────────────────────────────────────┘   │   │
│  └─────────────────────────────────────────────────┘   │
│           ▲                  ▲                         │
│           │                  │                         │
│  ┌────────┴──────────────────┴─────────┐               │
│  │      Docker Socket /var/run/        │               │
│  │      docker.sock                   │               │
│  └────────────────────────────────────┘               │
│                                                         │
│  ┌─────────┐  ┌─────────┐  ┌─────────┐  ┌─────────┐   │
│  │Container│  │Container│  │Container│  │Container│   │
│  │    1    │  │    2    │  │    3    │  │    4    │   │
│  └─────────┘  └─────────┘  └─────────┘  └─────────┘   │
│                                                         │
└─────────────────────────────────────────────────────────┘
```

---

## 🛠️ Troubleshooting

### Container won't start

```bash
# Check if port 5000 is in use
sudo netstat -tlnp | grep 5000

# If port is used, change port in docker-compose.yml
ports:
  - "5001:5000"  # Use port 5001 instead
```

### Cannot access Docker socket

```bash
# Check socket permissions
ls -la /var/run/docker.sock

# If needed, fix permissions
sudo chmod 666 /var/run/docker.sock
```

### Logs not being captured

```bash
# Verify container is running
docker ps -a

# Check monitor logs
docker logs container-monitor

# Test API manually
curl http://localhost:5000/api/status
```

---

## 📝 License

This project is MIT Licensed - see the [LICENSE](LICENSE) file for details.

---

## 🙏 Acknowledgments

- Built with [Flask](https://flask.palletsprojects.com/)
- Uses [Docker SDK for Python](https://docker-py.readthedocs.io/)
- Inspired by the need for simple, local container monitoring

---

## 📧 Support

If you have questions or issues:
1. Check the [Troubleshooting](#-troubleshooting) section
2. Open an issue on [GitHub](https://github.com/aiuserchao/container-monitor/issues)

---

<div align="center">
  <sub>Made with ❤️ by Kevin Fan</sub>
</div>