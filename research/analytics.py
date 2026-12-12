from collections import Counter
from datetime import date,datetime,time,timedelta,timezone
from urllib.parse import urlencode
from fastapi import HTTPException
from .models import Company,Response,Task
from .demo_data import DEMO_MARKER
from questions import Q_MAP

FILTER_KEYS=('q','size','activity','eligibility','company_id','from_date','to_date','sort')

def parse_filters(params):
    result={k:str(params.get(k,''))[:180] for k in FILTER_KEYS}
    result['origin'] = 'demo' if params.get('origin') == 'demo' else ''
    for key in ('from_date','to_date'):
        if result[key]:
            try: date.fromisoformat(result[key])
            except ValueError: raise HTTPException(422,'Fecha inválida. Usa AAAA-MM-DD.')
    if result['from_date'] and result['to_date'] and result['from_date']>result['to_date']: raise HTTPException(422,'La fecha inicial debe ser anterior a la final.')
    if result['company_id'] and not result['company_id'].isdigit(): raise HTTPException(422,'Código de empresa inválido.')
    return result

def in_period(value,filters):
    if not value: return not filters['from_date'] and not filters['to_date']
    # Los filtros corresponden a fechas de campo de Colombia, almacenadas en UTC.
    from zoneinfo import ZoneInfo
    if value.tzinfo is None: value=value.replace(tzinfo=timezone.utc)
    day=value.astimezone(ZoneInfo('America/Bogota')).date().isoformat()
    return (not filters['from_date'] or day>=filters['from_date']) and (not filters['to_date'] or day<=filters['to_date'])

def filtered_records(db,params):
    f=parse_filters(params)
    demo = Company.name.contains(DEMO_MARKER.strip())
    companies = db.query(Company).filter(demo if f['origin'] == 'demo' else ~demo).all()
    if f['q']:
        term=f['q'].casefold(); companies=[c for c in companies if term in f'{c.name} {c.barrio} {c.code}'.casefold()]
    if f['size']: companies=[c for c in companies if c.size==f['size']]
    if f['activity']: companies=[c for c in companies if c.activity==f['activity']]
    if f['eligibility']: companies=[c for c in companies if c.eligibility_status==f['eligibility']]
    if f['company_id']: companies=[c for c in companies if c.id==int(f['company_id'])]
    ids={c.id for c in companies}
    responses=[r for r in db.query(Response).all() if r.company_id in ids and in_period(r.created_at,f)]
    # Fechas filtran la fecha propia del registro, no excluyen respuestas de empresas antiguas.
    visible_companies=[c for c in companies if in_period(c.created_at,f)]
    key={'name':lambda c:c.name.casefold(),'size':lambda c:c.size,'recent':lambda c:-c.id}.get(f['sort'],lambda c:-c.id)
    visible_companies.sort(key=key)
    return visible_companies,responses,f

def is_valid(response):
    return response.status=='complete' and response.consent_id is not None and response.company.eligible

def distribution(responses,code):
    q=Q_MAP['mercado'][code]
    values=[r.data.get(code) for r in responses]
    if q['kind']=='multi': values=[v for v in values if isinstance(v,list) and v and len(v)==len(set(v)) and all(x in q['choices'] for x in v)]
    elif q['kind']=='select': values=[v for v in values if isinstance(v,str) and v in q['choices']]
    elif q['kind']=='scale': values=[v for v in values if type(v) is int and 1<=v<=5]
    else: values=[v for v in values if v is not None and v!='']
    n=len(values)
    counts=Counter(x for v in values for x in v) if q['kind']=='multi' else Counter(str(v) for v in values)
    return {'code':code,'label':q['label'],'multiple':q['kind']=='multi','unit':'participantes','scope':'surveys','n':n,'rows':[{'label':k,'count':v,'percent':round(100*v/n,1)} for k,v in counts.most_common()]}

def build_analysis(db,companies,responses):
    valid=[r for r in responses if is_valid(r)]
    surveys=[r for r in valid if r.category=='mercado']
    codes=[code for code,q in Q_MAP['mercado'].items() if q['kind'] in ('select','multi','scale')]
    stats={'companies':len(companies),'eligible':sum(c.eligible for c in companies),'pending':sum(c.eligibility_status=='pendiente' for c in companies),'survey':sum(r.category=='mercado' for r in responses),'valid_surveys':len(surveys),'interviews':sum(r.category=='entrevista' for r in valid),'tests':sum(r.category=='prototipo' for r in valid),'drafts':sum(r.status=='draft' for r in responses),'legacy':sum(r.status=='legacy_pending' for r in responses),'progress':db.query(Task).filter_by(completed=True).count(),'tasks':db.query(Task).count()}
    prices=[r.data['M20'] for r in surveys if type(r.data.get('M20')) is int and r.data['M20']>=0]
    distributions={}
    for code,label,values in [('company_size','Tamaño empresarial de las candidatas',[c.size for c in companies]),('company_activity','Actividad económica de las candidatas',[c.activity for c in companies])]:
        n=len(values)
        distributions[code]={'code':code,'label':label,'multiple':False,'scope':'companies','unit':'empresas','n':n,'rows':[{'label':k,'count':v,'percent':round(100*v/n,1)} for k,v in Counter(values).most_common()]}
    vat_labels={'general_todos':'Sí, IVA general (todos los productos)','algunos_productos':'Sí, IVA solo en algunos productos','no_aplica':'No maneja IVA','por_confirmar':'Por confirmar / sin dato'}
    raw_regimes=[(getattr(c,'vat_regime',None) or 'por_confirmar') for c in companies]
    n_vat=len(raw_regimes)
    distributions['company_vat_regime']={'code':'company_vat_regime','label':'Manejo de IVA en las empresas registradas','multiple':False,'scope':'companies','unit':'empresas','n':n_vat,'rows':[{'label':vat_labels.get(k,k),'count':v,'percent':round(100*v/n_vat,1)} for k,v in Counter(raw_regimes).most_common()]}
    resp_rates=[(f"{c.vat_rate} % ({'Tarifa general' if c.vat_rate=='19' else 'Tarifa reducida'})" if getattr(c,'vat_rate','') in ('5','19') else 'Por definir') for c in companies if getattr(c,'vat_regime',None) in ('general_todos','algunos_productos')]
    n_rates=len(resp_rates)
    distributions['company_vat_rate']={'code':'company_vat_rate','label':'Tarifa de IVA predominante (empresas responsables)','multiple':False,'scope':'companies','unit':'empresas responsables','n':n_rates,'rows':[{'label':k,'count':v,'percent':round(100*v/n_rates,1)} for k,v in Counter(resp_rates).most_common()]}
    c_gen=raw_regimes.count('general_todos'); c_part=raw_regimes.count('algunos_productos'); c_no=raw_regimes.count('no_aplica'); c_pend=n_vat-c_gen-c_part-c_no; c_resp=c_gen+c_part
    vat_summary={'total':n_vat,'responsible':c_resp,'responsible_percent':round(100*c_resp/n_vat,1) if n_vat else 0.0,'general':c_gen,'partial':c_part,'not_responsible':c_no,'not_responsible_percent':round(100*c_no/n_vat,1) if n_vat else 0.0,'pending':c_pend,'pending_percent':round(100*c_pend/n_vat,1) if n_vat else 0.0}
    distributions.update({code:distribution(surveys,code) for code in codes})
    is_demo = any(DEMO_MARKER.strip() in c.name for c in companies) or any(
        DEMO_MARKER.strip() in r.company.name for r in responses
    )
    for item in distributions.values():
        item['demo'] = is_demo
    limitations = (
        'Las distribuciones empresariales incluyen las candidatas filtradas. '
        'Las encuestas requieren consentimiento, estado completo y elegibilidad. '
        'Las categorías de tamaño reflejan el dato guardado. El registro público anterior agrupaba micro y pequeña empresa. '
        'M21 indica interés declarado en una invitación o demostración. El uso requiere evidencia adicional. '
        'Una muestra por conveniencia no permite generalizar a Bucaramanga. '
        'En selección múltiple los porcentajes pueden sumar más del 100 %.'
    )
    if is_demo:
        limitations = 'DEMOSTRACIÓN · Datos sintéticos. Excluir del informe de campo. ' + limitations
    return {
        'stats': stats, 'distributions': distributions,
        'sizes': dict(Counter(c.size for c in companies)),
        'activities': dict(Counter(c.activity for c in companies)), 'vat_summary': vat_summary,
        'price': {'n': len(prices), 'mean': round(sum(prices)/len(prices), 2) if prices else None},
        'limitations': limitations,
    }

def query_string(filters): return urlencode({k:v for k,v in filters.items() if v})
