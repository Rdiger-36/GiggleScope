"""Asks the running GiggleScope whether it still measures. Used by the container health check."""
import sys
import urllib.request

import config

try:
    # No proxy from the environment: this request never leaves the machine
    urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://{config.BIND}:{config.PORT}/health", timeout=4).close()
except OSError:
    sys.exit(1)
