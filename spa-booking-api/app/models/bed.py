from datetime import datetime

from app.extensions import db


class Bed(db.Model):
    __tablename__ = 'beds'

    id = db.Column(db.Integer, primary_key=True)
    shop_id = db.Column(db.Integer, db.ForeignKey('shops.id'), nullable=False, index=True)
    name = db.Column(db.String(50), nullable=False)
    status = db.Column(db.String(10), nullable=False, default='active')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    shop = db.relationship('Shop', back_populates='beds')

    __table_args__ = (
        db.UniqueConstraint('shop_id', 'name', name='uq_bed_shop_name'),
        db.CheckConstraint("status IN ('active', 'inactive')", name='check_bed_status'),
    )

    def to_dict(self):
        return {'bedId': self.id, 'shopId': self.shop_id, 'name': self.name, 'status': self.status}
