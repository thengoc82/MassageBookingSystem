from dotenv import load_dotenv

load_dotenv()

from app import create_app

app = create_app()



def _package_sync_loop(interval_seconds=3600):
    """Local development stand-in for a daily cron job: top up package bookings every hour."""
    import time
    while True:
        try:
            with app.app_context():
                from app.services import package_service
                print('Package sync:', package_service.sync_all(), flush=True)
        except Exception as error:  # keep the loop alive whatever one run does
            print('Package sync failed:', type(error).__name__, flush=True)
        time.sleep(interval_seconds)


if __name__ == '__main__':
    import os
    import threading
    if os.environ.get('WERKZEUG_RUN_MAIN') == 'true' or not app.debug:
        threading.Thread(target=_package_sync_loop, daemon=True).start()
    app.run(host='0.0.0.0', port=5000, debug=True)
