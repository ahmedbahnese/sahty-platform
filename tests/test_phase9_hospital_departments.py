"""Phase 9 triple: department catalog/inbox, stopped, direct API."""
import uuid
from werkzeug.security import generate_password_hash
from src.models.lab_imaging import LabTestCatalog
from src.models.provider import ProviderRegistration
from src.models.provider_foundation import HospitalRequest
from src.models.user import User, db

def _user(t):
    e=f"p9-{t}-{uuid.uuid4().hex}@test.com"
    u=User(username=e.split('@')[0],email=e,password_hash=generate_password_hash('Secret123!'),user_type=t,is_active=True)
    db.session.add(u);db.session.commit();return u
def _login(c,u,p='Secret123!'):
    r=c.post('/api/auth/login',json={'identifier':u.email,'password':p});assert r.status_code==200,r.get_json();return {'Authorization':f"Bearer {r.get_json()['token']}"}
def _hospital():
    u=_user('hospital');r=ProviderRegistration(user_id=u.id,provider_type='hospital',legal_name='مستشفى',license_number='H9',phone='010',address='x',city='القاهرة',status='approved',details={'published':True,'accepting_orders':True});db.session.add(r);db.session.commit();return u,r

def test_department_catalog_request_inbox_only_members(client):
    h,reg=_hospital(); hh=_login(client,h); patient=_user('patient'); ph=_login(client,patient)
    lab=client.post('/api/provider/hospital/departments',headers=hh,json={'department_type':'lab','name':'معمل أ'}).get_json()['department']
    lab2=client.post('/api/provider/hospital/departments',headers=hh,json={'department_type':'lab','name':'معمل ب'}).get_json()['department']
    cat=LabTestCatalog(code=f'CBC-{uuid.uuid4().hex[:6]}',name_ar='صورة دم',name_en='CBC');db.session.add(cat);db.session.commit()
    item=client.post(f"/api/provider/hospital/departments/{lab['id']}/items",headers=hh,json={'catalog_item_id':cat.id,'price_egp':120,'duration_minutes':60})
    assert item.status_code==201,item.get_json()
    # staff bound to lab2 only
    email=f"lab2-{uuid.uuid4().hex}@test.com"
    created=client.post('/api/provider/hospital/staff',headers=hh,json={'email':email,'permission':'lab','department_id':lab2['id'],'temp_password':'TempPass123!'})
    assert created.status_code==201,created.get_json()
    member=User.query.filter_by(email=email).first(); mh=_login(client,member,'TempPass123!')
    client.post('/api/auth/change-password',headers=mh,json={'current_password':'TempPass123!','new_password':'NewSecure123!'}); mh=_login(client,member,'NewSecure123!')
    assert client.get(f"/api/provider/hospital/departments/{lab['id']}/inbox",headers=mh).status_code==403
    ok=client.post('/api/provider/hospital/requests',headers=ph,json={'hospital_user_id':h.id,'request_type':'lab','department_id':lab['id'],'patient_name':'مريض','contact_phone':'010','items':[{'catalog_item_id':cat.id,'quantity':1}]})
    assert ok.status_code==201,ok.get_json()
    assert ok.get_json()['request']['items_snapshot'][0]['price_egp']==120
    inbox=client.get(f"/api/provider/hospital/departments/{lab['id']}/inbox",headers=hh).get_json()
    assert [r['id'] for r in inbox['requests']]==[ok.get_json()['request']['id']]
    assert client.get('/api/provider/hospital/requests',headers=mh).get_json()['requests']==[]

def test_stopped_and_direct_api_rejections(client):
    h,reg=_hospital(); hh=_login(client,h); ph=_login(client,_user('patient'))
    other,_=_hospital(); oh=_login(client,other)
    dept=client.post('/api/provider/hospital/departments',headers=hh,json={'department_type':'pharmacy','name':'صيدلية','accepting_orders':False}).get_json()['department']
    foreign=client.post('/api/provider/hospital/departments',headers=oh,json={'department_type':'pharmacy','name':'أخرى'}).get_json()['department']
    base={'hospital_user_id':h.id,'request_type':'pharmacy','patient_name':'م','contact_phone':'010'}
    assert client.post('/api/provider/hospital/requests',headers=ph,json=base).status_code==400
    r=client.post('/api/provider/hospital/requests',headers=ph,json={**base,'department_id':foreign['id']});assert r.status_code==400 and 'لا يتبع' in r.get_json()['message']
    r=client.post('/api/provider/hospital/requests',headers=ph,json={**base,'department_id':dept['id']});assert r.status_code==409 and 'موقوف' in r.get_json()['message']
    assert HospitalRequest.query.filter_by(hospital_user_id=h.id).count()==0
    # legacy unclassified stays readable in general inbox
    old=HospitalRequest(hospital_user_id=h.id,request_type='lab',patient_name='قديم',contact_phone='010',status='new');db.session.add(old);db.session.commit()
    rows=client.get('/api/provider/hospital/requests?department_id=unclassified',headers=hh).get_json()['requests']
    assert [r['id'] for r in rows]==[old.id] and rows[0]['department_label_ar']=='غير مصنف'
