"""Distinct editorial compositions. Images are optional, project-bound, never fabricated."""
from motion_templates import Element, Sequence, rel

def build(template,c,d):
    es=[]
    def add(kind,text,x,y,w,h,size=.06,at=0,**style):
        es.append(Element(kind,rel(x,y,w,h),text=text or '',style={'font_kind':'display','size_ratio':size,'center':True,'max_lines':4,**style},t_in=at,anim_in='mask_wipe',anim_in_dur=min(.28,d)))
    title=c.get('title','')
    if template=='investigative_findings':
        facts=c.get('findings',[])[:4]; n=max(1,len(facts))
        if title and title.lower() not in ('key findings','investigative findings'): add('title',title,.08,.05,.84,.15,.085)
        for i,f in enumerate(facts):
            y=.23+i*.68/n if n>1 else .30
            add('body',f,.10,y,.80,.60/n if n>1 else .40,.085 if n>1 else .115,i*.5,plate='#E8DCC6',color='#17191C',group=i)
    elif template=='chronological_timeline':
        events=c.get('events',[])[:4]; n=max(1,len(events)); cell=.88/n
        if title and title.lower()!='sequence of events': add('title',title,.06,.05,.88,.15,.08)
        for i,e in enumerate(events):
            x=.06+i*cell; at=i*.5
            add('divider','',x,.42,cell-.015,.008,at=at,color='#E4B76B',group=i)
            add('marker','',x+cell/2-.008,.407,.016,.025,at=at,color='#E4B76B',group=i)
            add('date',e.get('date'),x,.23,cell-.015,.15,.085,at,color='#F5C879',group=i)
            add('event',e.get('event'),x,.49,cell-.015,.40,.062,at,group=i)
    else:
        if title and title.lower() not in ('discrepancy','contradictory statements'): add('title',title,.06,.04,.88,.13,.075)
        for i,k in enumerate(('verified','conflicting')):
            if not c.get(k): continue
            x=.055+i*.46; at=i*.5; tint=('#173E59','#68451F')[i]
            add('label',c.get(k+'_label',''),x,.20,.43,.13,.07,at,plate=tint,group=i)
            add('body',c[k],x,.36,.43,.52,.071,at,plate=tint,group=i)
    return Sequence(template,d,elements=es,meta={'layout':'cinematic_v3'})
