-- Telegram all-services stage 1: linked-owner read snapshot only.
-- Additive/reversible: one SECURITY DEFINER function, execute granted only
-- to sahty_telegram_app. No table/column/data changes. Rollback: revoke
-- execute and drop function.
create schema if not exists sahty_private;

create or replace function sahty_private.telegram_read_snapshot(
  p_user_id integer, p_section text)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_patient_id integer;
  v_items jsonb := '[]'::jsonb;
begin
  if p_section not in ('notifications','appointments','orders',
                       'medications','medical') then
    raise exception 'TELEGRAM_SECTION_INVALID';
  end if;
  if not exists (
    select 1 from public.telegram_links
    where user_id = p_user_id and linked_at is not null
      and revoked_at is null) then
    raise exception 'TELEGRAM_NOT_LINKED';
  end if;
  select id into v_patient_id from public.patients
   where user_id = p_user_id order by id limit 1;

  if p_section = 'notifications' then
    select coalesce(jsonb_agg(x order by x_created desc), '[]'::jsonb)
      into v_items from (
      select jsonb_build_object('title', title, 'message', message,
        'is_read', coalesce(is_read,false), 'created_at', created_at) x,
        created_at x_created
      from public.notifications where user_id = p_user_id
      order by created_at desc limit 10) s;
  elsif p_section = 'appointments' and v_patient_id is not null then
    select coalesce(jsonb_agg(x order by x_date), '[]'::jsonb)
      into v_items from (
      select jsonb_build_object('id', a.id,
        'doctor', trim(coalesce(d.first_name,'') || ' ' || coalesce(d.last_name,'')),
        'specialization', d.specialization,
        'appointment_date', a.appointment_date, 'status', a.status,
        'appointment_type', a.appointment_type, 'fee', a.fee) x,
        a.appointment_date x_date
      from public.appointments a
      left join public.doctors d on d.id = a.doctor_id
      where a.patient_id = v_patient_id
        and a.appointment_date >= now() - interval '1 day'
      order by a.appointment_date limit 10) s;
  elsif p_section = 'orders' then
    select coalesce(jsonb_agg(x order by x_created desc), '[]'::jsonb)
      into v_items from (
      select * from (
        select jsonb_build_object('kind','lab','id',id,'title',test_name,
          'status',coalesce(flow_status,status),'total_egp',total_egp,
          'created_at',created_at) x, created_at x_created
          from public.lab_requests where requesting_user_id = p_user_id
        union all
        select jsonb_build_object('kind','radiology','id',id,
          'title',coalesce(scan_type,'أشعة'),
          'status',coalesce(flow_status,status),'total_egp',total_egp,
          'created_at',created_at), created_at
          from public.radiology_requests
          where requesting_user_id = p_user_id
        union all
        select jsonb_build_object('kind','pharmacy','id',id,
          'title','طلب صيدلية','status',coalesce(flow_status,status),
          'total_egp',total_egp,'created_at',created_at), created_at
          from public.pharmacy_orders where patient_id = v_patient_id
        union all
        select jsonb_build_object('kind','home_care','id',id,
          'title',service_type,'status',coalesce(flow_status,status),
          'total_egp',total_egp,'created_at',created_at), created_at
          from public.nursing_service_requests
          where patient_id = p_user_id or requested_by_user_id = p_user_id
      ) u order by x_created desc limit 10) s;
  elsif p_section = 'medications' and v_patient_id is not null then
    select coalesce(jsonb_agg(x order by x_name), '[]'::jsonb)
      into v_items from (
      select jsonb_build_object('id',m.id,'name',m.name,
        'dosage',m.dosage,'frequency',m.frequency,
        'instructions',m.instructions,
        'reminder_enabled',coalesce(m.reminder_enabled,false),
        'times', coalesce((select jsonb_agg(to_char(s.time_of_day,'HH24:MI')
          order by s.time_of_day) from public.medication_schedules s
          where s.medication_id=m.id and coalesce(s.is_active,true)),'[]'::jsonb)) x,
        m.name x_name
      from public.medications m
      where m.patient_id=v_patient_id and coalesce(m.is_active,true)
        and not coalesce(m.is_completed,false)
      order by m.name limit 20) s;
  elsif p_section = 'medical' and v_patient_id is not null then
    return jsonb_build_object('section',p_section,'patient',(
      select jsonb_build_object('name',trim(first_name||' '||last_name),
        'blood_type',blood_type,'height',height,'weight',weight)
      from public.patients where id=v_patient_id),
      'allergies',coalesce((select jsonb_agg(allergen order by allergen)
        from public.allergies where patient_id=v_patient_id),'[]'::jsonb),
      'diseases',coalesce((select jsonb_agg(name order by name)
        from public.diseases where patient_id=v_patient_id
          and coalesce(status,'active') <> 'resolved'),'[]'::jsonb),
      'surgeries',coalesce((select jsonb_agg(name order by surgery_date desc nulls last)
        from (select * from public.surgeries where patient_id=v_patient_id
              order by surgery_date desc nulls last limit 10) q),'[]'::jsonb),
      'vaccinations',coalesce((select jsonb_agg(vaccine_name order by date_given desc nulls last)
        from (select * from public.vaccinations where patient_id=v_patient_id
              order by date_given desc nulls last limit 10) q),'[]'::jsonb),
      'medications',coalesce((select jsonb_agg(name order by name)
        from public.medications where patient_id=v_patient_id
          and coalesce(is_active,true) and not coalesce(is_completed,false)
          and coalesce(in_medical_record,true)),'[]'::jsonb),
      'counts',jsonb_build_object(
        'lab_tests',(select count(*) from public.lab_tests where patient_id=v_patient_id),
        'radiology',(select count(*) from public.radiology_scans where patient_id=v_patient_id),
        'vitals',(select count(*) from public.vital_signs_readings where patient_id=v_patient_id)));
  end if;
  return jsonb_build_object('section',p_section,'items',v_items);
end;
$$;

revoke all on function sahty_private.telegram_read_snapshot(integer,text)
  from public, anon, authenticated;
grant execute on function sahty_private.telegram_read_snapshot(integer,text)
  to sahty_telegram_app;
