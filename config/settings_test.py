from .settings import *  # noqa: F403
from .settings import MIDDLEWARE, REST_FRAMEWORK

DEBUG = False
SECRET_KEY = "test-only-secret-key-that-is-long-enough-for-hs256"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
# High enough to stay out of the way; the throttling test lowers it.
REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["auth"] = "10000/min"
# Static files are not collected for tests.
MIDDLEWARE.remove("whitenoise.middleware.WhiteNoiseMiddleware")
