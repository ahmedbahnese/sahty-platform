"""إدارة محتوى الموقع (Website CMS).

صف واحد لوثيقة المحتوى: مسودة ومنشور منفصلان، وجدول نسخ لكل نشر
للتراجع. التدقيق في audit_logs القائم (resource='website_cms').
الجداول تُنشأ ذاتيًا بنمط المشروع (checkfirst) لأن التطبيق لا يشغّل
migrations عند الإقلاع على Vercel.
"""
from datetime import datetime

from src.models.user import db


class SiteCmsDocument(db.Model):
    __tablename__ = 'site_cms_document'

    id = db.Column(db.Integer, primary_key=True)
    draft_json = db.Column(db.JSON, nullable=False, default=dict)
    published_json = db.Column(db.JSON, nullable=False, default=dict)
    version = db.Column(db.Integer, nullable=False, default=0)
    draft_updated_by = db.Column(db.String(160))
    draft_updated_at = db.Column(db.DateTime)
    published_by = db.Column(db.String(160))
    published_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class SiteCmsVersion(db.Model):
    __tablename__ = 'site_cms_versions'

    id = db.Column(db.Integer, primary_key=True)
    version = db.Column(db.Integer, nullable=False, index=True)
    document_json = db.Column(db.JSON, nullable=False, default=dict)
    published_by = db.Column(db.String(160))
    note = db.Column(db.String(200), default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def meta(self):
        return {
            'version': self.version,
            'published_by': self.published_by,
            'note': self.note or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }
