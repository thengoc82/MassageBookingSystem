"""Bank transfers coming in through SePay, whether pushed (webhook) or pulled (one on-demand check)."""
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation

from flask import current_app

from app.extensions import db
from app.models.bank_transaction import BankTransaction
from app.models.package import MembershipPackage
from app.models.payment import Payment
from app.services import package_service as PackageService
from app.services import payment_service as PaymentService
from app.utils.errors import APIError, ValidationError

API_URL = 'https://my.sepay.vn/userapi/transactions/list'
MIN_SECONDS_BETWEEN_CALLS = 3  # SePay rate-limits its API; one call serves everybody who asked meanwhile
_lock = threading.Lock()
_last_call = 0.0


def _match(content, amount):
    """Find the open bill or package whose transfer code appears in the bank's transfer text."""
    text = re.sub(r'[^A-Z0-9]', '', (content or '').upper())
    for payment in Payment.query.filter(Payment.status == 'pending', Payment.method.in_(('qr', 'bank_transfer'))):
        if payment.reference and payment.reference.upper() in text:
            return 'payment', payment
    for package in MembershipPackage.query.filter_by(status='pending'):
        if package.code.upper() in text:
            return 'package', package
    return None, None


def ingest(data):
    """Record one SePay notification and confirm the bill/package it pays for. Safe to repeat."""
    if data.get('transferType') != 'in':
        return
    amount = data.get('transferAmount')
    if isinstance(amount, float) and amount.is_integer():
        amount = int(amount)
    if type(amount) is not int:
        raise ValidationError('transferAmount must be a whole number')
    account = current_app.config.get('SEPAY_ACCOUNT_NUMBER')
    if account and str(data.get('accountNumber', '')) != account:
        return
    external_id = str(data.get('id') or data.get('referenceCode') or '')
    if not external_id:
        raise ValidationError('A transaction id is required')
    if BankTransaction.query.filter_by(external_id=external_id).first() is not None:
        return  # already handled (a retry, or seen by an earlier check)
    row = BankTransaction(
        external_id=external_id, amount=amount, content=str(data.get('content') or '')[:500],
        bank_reference=str(data.get('referenceCode') or '')[:64] or None,
        account_number=str(data.get('accountNumber') or '')[:30] or None,
        transaction_time=str(data.get('transactionDate') or '')[:30] or None, result='unmatched')
    kind, target = _match(f"{data.get('code') or ''} {data.get('content') or ''}", amount)
    if target is not None:
        expected = target.amount if kind == 'payment' else target.price
        row.result = 'matched' if expected == amount else 'amount_mismatch'
        if kind == 'payment':
            row.payment_id = target.id
        else:
            row.package_id = target.id
    db.session.add(row)
    db.session.commit()
    if row.result == 'matched':
        if kind == 'payment':
            PaymentService.confirm(target.id, 'sepay')
        else:
            PackageService.confirm(target.id, 'sepay')
    else:
        current_app.logger.warning('SePay transfer %s of %s needs an admin (%s)', external_id, amount, row.result)


def _normalise(item):
    """SePay's list format -> the webhook's format, so both go through ingest()."""
    try:
        money_in = Decimal(str(item.get('amount_in') or '0'))
    except InvalidOperation:
        money_in = Decimal(0)
    return {
        'id': item.get('id'), 'transferType': 'in' if money_in > 0 else 'out',
        'transferAmount': int(money_in), 'content': item.get('transaction_content'),
        'code': item.get('code'), 'referenceCode': item.get('reference_number'),
        'accountNumber': item.get('account_number'), 'transactionDate': item.get('transaction_date'),
    }


def _fetch(token, limit):
    params = {'limit': limit}
    account = current_app.config.get('SEPAY_ACCOUNT_NUMBER')
    if account:
        params['account_number'] = account
    request = urllib.request.Request(
        f'{API_URL}?{urllib.parse.urlencode(params)}',
        headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            body = json.load(response)
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        current_app.logger.warning('SePay check failed: %s', error)
        raise APIError('SEPAY_UNAVAILABLE', 'Could not reach the bank gateway. Please try again in a moment.', 502) from error
    transactions = body.get('transactions') if isinstance(body, dict) else None
    return transactions if isinstance(transactions, list) else []


def check_now(limit=30):
    """Ask SePay once for the latest transfers and confirm whatever they pay for."""
    global _last_call
    token = current_app.config.get('SEPAY_API_TOKEN')
    if not token:
        raise APIError('SEPAY_NOT_CONFIGURED', 'Checking payments is not enabled on this server.', 503)
    with _lock:
        if time.monotonic() - _last_call < MIN_SECONDS_BETWEEN_CALLS:
            return  # someone just asked; their result already covers this request
        transactions = _fetch(token, limit)
        _last_call = time.monotonic()
    for item in transactions:
        if isinstance(item, dict):
            try:
                ingest(_normalise(item))
            except ValidationError:
                db.session.rollback()
