"""CyberGuard AI backend package.

Kept deliberately light: importing the package must not import heavy
libraries, because the dashboard imports ``backend.config`` and
``backend.dataset`` directly.
"""

__version__ = "3.3.1"
