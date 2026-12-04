from flask import request

from app.blueprints.admin import admin_bp
from app.models.bank_transaction import BankTransaction
from app.utils import success_response
from app.utils.decorators import role_required


def _serialize(row):
    return {
        'id': row.id, 'amount': row.amount, 'content': row.content, 'bankReference': row.bank_reference,
        'accountNumber': row.account_number, 'transactionTime': row.transaction_time, 'result': row.result,
        'paymentId': row.payment_id, 'packageId': row.package_id, 'resolvedBy': row.resolved_by,
        'receivedAt': row.created_at.isoformat() if row.created_at else None,
    }


@admin_bp.route('/bank-transactions', methods=['GET'])
@role_required('admin')
def list_bank_transactions():
    """Money the bank reported, newest first. ?result=unmatched|amount_mismatch|matched filters it."""
    query = BankTransaction.query
    result = request.args.get('result')
    if result in ('matched', 'amount_mismatch', 'unmatched'):
        query = query.filter_by(result=result)
    return success_response([_serialize(r) for r in query.order_by(BankTransaction.id.desc()).limit(200)])
