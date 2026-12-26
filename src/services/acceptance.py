"""Phase 8: acceptance_mode نواة استقبال واحدة لكل مقدم."""
MODES = ('appointment', 'offer', 'instant')
LABELS_AR = {'appointment': 'حجز بموعد', 'offer': 'عرض من المقدم',
             'instant': 'طلب كتالوج فوري'}
ACTIONS = {
    'appointment': ['confirm', 'reject', 'propose_alternative'],
    'offer': ['submit_offer', 'decline'],
    'instant': ['accept', 'reject', 'request_info'],
}
ROLE_MODES = {
    'doctor': ('appointment',),
    'nurse': ('offer',),
    'pharmacy': ('instant',), 'lab': ('instant',),
    'laboratory': ('instant',), 'radiology': ('instant',),
    'radiology_center': ('instant',), 'hospital': ('instant',),
    'blood_bank': ('instant',),
}
KIND_MODES = {'appointment': 'appointment', 'home_care': 'offer',
              'lab': 'instant', 'radiology': 'instant',
              'pharmacy': 'instant', 'hospital': 'instant'}

def default_mode(role):
    return ROLE_MODES.get(role, ('instant',))[0]

def validate_mode(role, mode):
    if mode is None or mode == '':
        return default_mode(role), None
    if mode not in MODES:
        return None, 'طريقة استقبال غير معروفة.'
    if mode not in ROLE_MODES.get(role, ('instant',)):
        return None, ('طريقة الاستقبال لا تناسب نوع مقدم الخدمة — '
                      f'المسموح: {LABELS_AR[default_mode(role)]}.')
    return mode, None

def payload(mode):
    mode = mode if mode in MODES else 'instant'
    return {'acceptance_mode': mode,
            'acceptance_mode_label_ar': LABELS_AR[mode],
            'acceptance_actions': ACTIONS[mode]}
