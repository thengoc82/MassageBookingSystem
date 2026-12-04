from app import create_app
from app.celery_app import celery
from app.services.hold_service import HoldService

app = create_app()


@celery.task(name='app.tasks.cleanup_expired_holds')
def cleanup_expired_holds():
    with app.app_context():
        return HoldService.cleanup_expired_holds()
