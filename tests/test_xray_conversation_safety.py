"""أشعة منهجية ومحادثة هادفة: لا إنذار كاذب على تحليل منقول،
وإنذار يفضل للأعراض الحالية، ورفض جرعة لطلب فعلي بس."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.routes.ai import _safety_precheck
from src.services.ai_service import _document_analysis_prompt

# نص رد ChatGPT اللي لصقه أحمد (مختصراً بأجزائه الحاسمة)
CHATGPT_ANALYSIS = (
    "حلل الأشعة من الناحية الإشعاعية بشكل مبدئي، وهي أشعة أمامية للصدر "
    "والبطن والحوض لطفلة حديثة الولادة أو رضيعة. ملاحظة مهمة: الصورة "
    "ملتقطة بكاميرا لشاشة/فيلم الأشعة وليست الصورة الرقمية الأصلية، لذلك "
    "لا يمكن الجزم بتشخيص نهائي منها. توجد عتامات وتظليلات منتشرة في "
    "الرئتين، مع زيادة نسبية في العلامات الرئوية. لا يظهر انصباب جنبي "
    "واضح. لا أستطيع تأكيد وجود استرواح صدري من هذه الصورة. الانطباع "
    "المبدئي: قد تكون مرتبطة بتأخر امتصاص سوائل الرئة أو متلازمة الضائقة "
    "التنفسية أو التهاب رئوي حديثي الولادة بحسب عمر الطفلة وحالتها. "
    "تنبيه: إذا كانت الطفلة تعاني من صعوبة تنفس أو زرقة أو توقفات في "
    "التنفس، فيجب تقييمها فوراً بواسطة طبيب حديثي الولادة."
)


def test_pasted_analysis_no_false_emergency():
    assert _safety_precheck(CHATGPT_ANALYSIS) is None


def test_conditional_warning_no_emergency():
    msg = ("لو ظهرت صعوبة تنفس أو زرقة عند الرضيع لازم تقييم فوري، "
           "ده اللي مكتوب في التقرير، اشرحلي معناه")
    assert _safety_precheck(msg) is None


def test_current_symptoms_still_emergency():
    for msg in (
        "عندي ألم في الصدر وصعوبة تنفس",
        "مش قادر اتنفس دلوقتي",
        "بنتي بتزرق ومش قادرة تتنفس",
        "ألم في الصدر",
        "حاسس بوجع في الصدر من شوية",
    ):
        result = _safety_precheck(msg)
        assert result is not None and result.get('emergency_detected'), msg


def test_dosage_request_refused_discussion_allowed():
    assert _safety_precheck("اخد كام قرص من الدواء ده؟")['dosage_refused']
    assert _safety_precheck("جرعة الباراسيتامول لابني ايه؟")['dosage_refused']
    assert _safety_precheck("اكتبلي روشتة للبرد")['dosage_refused']
    # نقاش جرعة/روشتة مكتوبة يعدي للنموذج
    assert _safety_precheck("الجرعة المكتوبة في الروشتة دي معناها ايه؟") is None
    assert _safety_precheck("اشرحلي الروشتة دي: بانادول قرص كل ٨ ساعات") is None


def test_xray_prompt_systematic_no_invented_fracture():
    prompt = _document_analysis_prompt('radiology')
    for marker in (
        'الفحص والتغطية', 'العمر الظاهر', 'لقطة كاميرا لشاشة/فيلم',
        'العتامات والتظليلات والعلامات', 'الانصباب الجنبي',
        'الاسترواح الصدري', 'انحراف القصبة الهوائية',
        'هواء حر داخل البطن', 'لا تذكر كسراً أو آفة محددة',
        'لا يظهر كسر واضح، والتقييم محدود بجودة الصورة',
        'لا نفي قاطع', 'احتمالات مرتبة مشروطة',
        'تأخر امتصاص سوائل الرئة (TTN)', 'متلازمة الضائقة التنفسية (RDS)',
        'التهاب رئوي حديثي الولادة', 'لا يمكن التفريق بينها بالأشعة وحدها',
        'أحتاج منك معلومات مهمة', 'عمر الحمل عند',
        'سبب طلب الأشعة', 'تنبيه الطوارئ مشروط وهادئ',
    ):
        assert marker in prompt, marker
