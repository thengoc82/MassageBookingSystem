import os
from datetime import timedelta


class Config:
    SECRET_KEY = os.getenv('SECRET_KEY', 'dev-secret-key')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        'connect_args': {'check_same_thread': False},
        'pool_pre_ping': True,
    }

    JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY', 'jwt-secret-key')
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(seconds=int(os.getenv('JWT_ACCESS_TOKEN_EXPIRES', 3600)))
    JWT_IDENTITY_CLAIM = 'identity'

    REDIS_URL = os.getenv('REDIS_URL', 'redis://localhost:6379/0')
    BOOKING_ACCESS_DELIVERY_PROVIDER = 'disabled'

    CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', 'redis://localhost:6379/1')
    CELERY_RESULT_BACKEND = os.getenv('CELERY_RESULT_BACKEND', 'redis://localhost:6379/1')

    TWILIO_ACCOUNT_SID = os.getenv('TWILIO_ACCOUNT_SID')
    TWILIO_AUTH_TOKEN = os.getenv('TWILIO_AUTH_TOKEN')
    TWILIO_PHONE_NUMBER = os.getenv('TWILIO_PHONE_NUMBER')

    OPENAI_API_KEY = os.getenv('OPENAI_API_KEY')
    OPENAI_MODEL = os.getenv('OPENAI_MODEL', 'gpt-4o')

    DEEPGRAM_API_KEY = os.getenv('DEEPGRAM_API_KEY')

    ELEVENLABS_API_KEY = os.getenv('ELEVENLABS_API_KEY')
    ELEVENLABS_VOICE_ID = os.getenv('ELEVENLABS_VOICE_ID')

    STRIPE_SECRET_KEY = os.getenv('STRIPE_SECRET_KEY')
    STRIPE_WEBHOOK_SECRET = os.getenv('STRIPE_WEBHOOK_SECRET')

    # Bank account shown on the QR / bank-transfer screen. Replace the demo values in the environment.
    PAYMENT_BANK_BIN = os.getenv('PAYMENT_BANK_BIN', '970436')
    PAYMENT_BANK_NAME = os.getenv('PAYMENT_BANK_NAME', 'Vietcombank')
    PAYMENT_BANK_ACCOUNT = os.getenv('PAYMENT_BANK_ACCOUNT', '0123456789')
    PAYMENT_BANK_HOLDER = os.getenv('PAYMENT_BANK_HOLDER', 'CONG TY AN NHIEN SPA')
    # Simulated bank webhook. Disabled unless a secret is set; development sets a demo one.
    PAYMENT_WEBHOOK_SECRET = os.getenv('PAYMENT_WEBHOOK_SECRET')

    # Real bank notifications via SePay (https://sepay.vn). Endpoint stays off until the key is set.
    SEPAY_API_KEY = os.getenv('SEPAY_API_KEY')
    SEPAY_ACCOUNT_NUMBER = os.getenv('SEPAY_ACCOUNT_NUMBER')
    # Read-only token for asking SePay about recent transfers on demand (the "check payment" button).
    SEPAY_API_TOKEN = os.getenv('SEPAY_API_TOKEN')

    POS_API_BASE_URL = os.getenv('POS_API_BASE_URL')
    POS_API_KEY = os.getenv('POS_API_KEY')

class DevelopmentConfig(Config):
    DEBUG = True
    PAYMENT_WEBHOOK_SECRET = os.getenv('PAYMENT_WEBHOOK_SECRET', 'dev-webhook-secret')
    BOOKING_ACCESS_DELIVERY_PROVIDER = 'terminal'
    SQLALCHEMY_DATABASE_URI = os.getenv('DATABASE_URL', 'sqlite:///dev.db')

class ProductionConfig(Config):
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = os.getenv('DATABASE_URL', 'sqlite:///prod.db')
    SQLALCHEMY_ENGINE_OPTIONS = {}

class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    SQLALCHEMY_ENGINE_OPTIONS = {}

config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig
}
