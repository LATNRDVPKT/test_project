"""
django_app/e_com/wsgi.py
WSGI entry point for the E-COM project.
"""

import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "e_com.settings")
application = get_wsgi_application()
