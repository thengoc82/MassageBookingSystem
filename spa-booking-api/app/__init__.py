import os

from flask import Flask, jsonify, request

from app.config import config
from app.extensions import cors, db, init_redis, jwt, migrate, socketio


def create_app(config_name=None):
    if config_name is None:
        config_name = os.getenv('FLASK_ENV', 'development')

    app = Flask(__name__)
    app.config.from_object(config[config_name])
    app.config['BOOKING_ACCESS_RUNTIME_ENV'] = config_name
    if config_name == 'production' and any(
        not isinstance(app.config.get(key), str) or len(app.config[key]) < 32
        for key in ('SECRET_KEY', 'JWT_SECRET_KEY')
    ):
        raise RuntimeError('Production requires SECRET_KEY and JWT_SECRET_KEY of at least 32 characters')

    if config_name != 'testing' and app.config.get('PAYMENT_PROVIDER') == 'sepay':
        missing_sepay = []
        if not app.config.get('SEPAY_WEBHOOK_SECRET') and not app.config.get('SEPAY_API_KEY'):
            missing_sepay.append('SEPAY_WEBHOOK_SECRET')
        if not app.config.get('SEPAY_ACCOUNT_NUMBER'):
            missing_sepay.append('SEPAY_ACCOUNT_NUMBER')
        if missing_sepay:
            app.logger.warning(
                'SePay payment configuration incomplete (%s mode). Missing required variables: %s',
                app.config.get('PAYMENT_ENVIRONMENT', 'test'),
                ', '.join(missing_sepay),
            )

    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    from app.utils.errors import Unauthorized

    @jwt.unauthorized_loader
    def missing_token(reason):
        return jsonify(Unauthorized().to_dict()), 401

    @jwt.invalid_token_loader
    def invalid_token(reason):
        return jsonify(Unauthorized('Invalid access token').to_dict()), 401

    @jwt.expired_token_loader
    def expired_token(header, payload):
        return jsonify(Unauthorized('Access token expired').to_dict()), 401
    socketio.init_app(app, cors_allowed_origins='*')
    cors.init_app(app)
    init_redis(app)

    from app.blueprints.admin import admin_bp
    from app.blueprints.auth import auth_bp
    from app.blueprints.bookings import bookings_bp
    from app.blueprints.public import public_bp
    from app.blueprints.therapist import therapist_bp
    from app.blueprints.voice_booking import voice_bp
    from app.models import (
        AppointmentHold,
        Booking,
        BookingAddon,
        BookingService,
        Course,
        Customer,
        CustomerRestriction,
        PaymentAttempt,
        Shop,
        Therapist,
        TherapistShift,
        User,
    )

    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(public_bp, url_prefix='/api')
    app.register_blueprint(bookings_bp, url_prefix='/api/bookings')
    app.register_blueprint(admin_bp, url_prefix='/api/admin')
    app.register_blueprint(therapist_bp, url_prefix='/api/therapists')
    app.register_blueprint(voice_bp, url_prefix='/api/voice')

    @app.cli.command('sync-packages')
    def sync_packages_command():
        """Book the coming days of every active package (run daily from cron / Task Scheduler)."""
        from app.services import package_service
        print(package_service.sync_all())

    from app.observability import install as install_observability
    install_observability(app)

    from app.utils.errors import register_error_handlers
    register_error_handlers(app)

    @app.after_request
    def prevent_booking_response_cache(response):
        if request.path.startswith((
            '/api/bookings', '/api/booking-access', '/api/admin/bookings',
            '/api/therapists/bookings', '/api/admin/customer-restrictions',
            '/api/admin/payments', '/api/admin/packages', '/api/admin/package-plans',
            '/api/admin/profile', '/api/admin/bank-transactions', '/api/packages',
            '/api/profile', '/api/loyalty', '/api/payments',
        )) or (
            request.path.startswith('/api/admin/shops/')
            and request.path.endswith('/available-slots')
        ) or (
            request.path.startswith('/api/shops/')
            and request.path.endswith('/available-slots')
        ):
            response.headers['Cache-Control'] = 'no-store'
        return response

    return app
