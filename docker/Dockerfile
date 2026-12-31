# Built from the root of the repository: docker build -f docker/Dockerfile .
# Debian instead of Alpine because nvidia-smi needs glibc
FROM python:3.15-slim
# iproute2: traffic of single connections. systemd: only systemctl and journalctl, to read timers and cron runs. pci.ids: names of graphics cards
RUN apt-get update && apt-get install -y --no-install-recommends iproute2 pci.ids systemd && rm -rf /var/lib/apt/lists/* \
 && mkdir -p /run/systemd/system && ln -s /proc/1/root/run/systemd/private /run/systemd/private \
 && install -d -o 1000 -g 1000 -m 700 /run/terminal   # whichever container creates the shared volume, the terminal may write to it
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --root-user-action=ignore -r /tmp/requirements.txt
COPY app /app
WORKDIR /app
# Name and commit of a published image, shown in the settings
ARG BUILD=""
ENV GIGGLESCOPE_BUILD=$BUILD
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s CMD ["python3", "healthcheck.py"]
CMD ["python3", "main.py"]
