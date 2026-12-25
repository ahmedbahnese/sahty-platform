from flask import Blueprint, request, jsonify
from src.models.user import db
from src.routes.auth import token_required, admin_required
import datetime
import re

feedback_bp = Blueprint('feedback', __name__)


class Feedback(db.Model):
    __tablename__ = 'feedback'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150))
    phone = db.Column(db.String(30))
    type = db.Column(db.String(30), nullable=False)  # complaint | suggestion | inquiry
    subject = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), default='new')  # new | reviewed | resolved
    admin_notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    @property
    def tracking_number(self):
        prefix = {'complaint': 'SHK', 'suggestion': 'SUG', 'inquiry': 'INQ'}.get(self.type, 'MSG')
        return f'{prefix}-{self.id:06d}' if self.id else None

    def to_dict(self):
        return {
            'id': self.id,
            'tracking_number': self.tracking_number,
            'name': self.name,
            'email': self.email,
            'phone': self.phone,
            'type': self.type,
            'subject': self.subject,
            'message': self.message,
            'status': self.status,
            'admin_notes': self.admin_notes,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


TYPE_LABELS = {
    'complaint': 'شكوى',
    'suggestion': 'اقتراح',
    'inquiry': 'استفسار',
}


@feedback_bp.route('/api/feedback', methods=['POST'])
def submit_feedback():
    try:
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return jsonify({'message': 'بيانات غير صالحة'}), 400
        labels = {'name': 'الاسم', 'type': 'نوع الرسالة', 'subject': 'الموضوع', 'message': 'الرسالة'}
        for field, label in labels.items():
            value = data.get(field)
            if not isinstance(value, str) or not value.strip():
                return jsonify({'message': f'حقل {label} مطلوب'}), 400
        if data['type'] not in TYPE_LABELS:
            return jsonify({'message': 'اختر نوع الرسالة: شكوى أو اقتراح أو استفسار'}), 400
        if len(data['name'].strip()) < 2 or len(data['name'].strip()) > 100:
            return jsonify({'message': 'الاسم يجب أن يكون بين حرفين و100 حرف'}), 400
        if len(data['subject'].strip()) > 200:
            return jsonify({'message': 'الموضوع طويل جدًا (200 حرف كحد أقصى)'}), 400
        if len(data['message'].strip()) < 5 or len(data['message'].strip()) > 5000:
            return jsonify({'message': 'الرسالة يجب أن تكون بين 5 و5000 حرف'}), 400
        email = data.get('email') or ''
        phone = data.get('phone') or ''
        if not isinstance(email, str) or not isinstance(phone, str):
            return jsonify({'message': 'بيانات التواصل غير صالحة'}), 400
        if email.strip() and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email.strip()):
            return jsonify({'message': 'البريد الإلكتروني غير صالح'}), 400
        if phone.strip() and not re.fullmatch(r'[+0-9][0-9\s-]{6,19}', phone.strip()):
            return jsonify({'message': 'رقم الهاتف غير صالح'}), 400

        # Attach logged-in user if token provided
        user_id = None
        auth_header = request.headers.get('Authorization', '')
        if auth_header.startswith('Bearer '):
            try:
                import jwt, os, hashlib
                from src.models.user import UserSession, User
                raw_token = auth_header[7:]
                secret = os.environ.get('JWT_SECRET') or os.environ.get('SESSION_SECRET')
                payload = jwt.decode(raw_token, secret, algorithms=['HS256'])
                token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
                session = UserSession.query.filter_by(
                    token_hash=token_hash, user_id=payload['user_id']
                ).first()
                if session and session.is_valid:
                    user_id = payload['user_id']
            except Exception:
                pass

        fb = Feedback(
            name=data['name'].strip(),
            email=email.strip() or None,
            phone=phone.strip() or None,
            type=data['type'],
            subject=data['subject'].strip(),
            message=data['message'].strip(),
            user_id=user_id,
        )
        db.session.add(fb)
        db.session.commit()
        messages = {
            'complaint': f'شكرًا لتواصلك معنا. تم استلام شكواك، ويمكنك متابعتها برقم الشكوى {fb.tracking_number}',
            'suggestion': 'شكرًا لمساعدتنا باقتراحك، سنراجعه بعناية',
            'inquiry': 'شكرًا لتواصلك معنا، سيتم الرد عليكم في أقرب وقت',
        }
        return jsonify({
            'message': messages[fb.type],
            'id': fb.id,
            'tracking_number': fb.tracking_number,
            'type': fb.type,
            'status': fb.status,
        }), 201
    except Exception:
        db.session.rollback()
        return jsonify({'message': 'تعذر إرسال الرسالة الآن، حاول مرة أخرى'}), 500


@feedback_bp.route('/api/feedback', methods=['GET'])
@token_required
@admin_required
def list_feedback(current_user):
    """للمؤسس والمشرفين فقط — عرض جميع الرسائل"""
    try:
        status_filter = request.args.get('status')
        type_filter = request.args.get('type')
        query = Feedback.query.order_by(Feedback.created_at.desc())
        if status_filter:
            query = query.filter_by(status=status_filter)
        if type_filter:
            query = query.filter_by(type=type_filter)
        items = query.limit(200).all()
        return jsonify({'feedback': [f.to_dict() for f in items], 'total': len(items)}), 200
    except Exception:
        return jsonify({'message': 'خطأ في جلب الرسائل'}), 500


@feedback_bp.route('/api/feedback/<int:feedback_id>', methods=['PATCH'])
@token_required
@admin_required
def update_feedback(current_user, feedback_id):
    """تحديث حالة الرسالة أو إضافة ملاحظة"""
    try:
        fb = db.session.get(Feedback, feedback_id)
        if not fb:
            return jsonify({'message': 'الرسالة غير موجودة'}), 404
        data = request.get_json(silent=True) or {}
        allowed_statuses = ('new', 'reviewed', 'resolved')
        if 'status' in data:
            if data['status'] not in allowed_statuses:
                return jsonify({'message': 'حالة غير صالحة'}), 400
            fb.status = data['status']
        if 'admin_notes' in data:
            fb.admin_notes = data['admin_notes']
        db.session.commit()
        return jsonify({'message': 'تم التحديث', 'feedback': fb.to_dict()}), 200
    except Exception:
        db.session.rollback()
        return jsonify({'message': 'خطأ في التحديث'}), 500
