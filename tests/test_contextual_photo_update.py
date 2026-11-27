import person_overlays as po

def test_half_windows():
    b=[dict(number=1,start_ms=0,end_ms=10000,text='Jane Example was young')]
    m=[dict(cue=1,person_id='p',name='Jane Example',said='Jane Example',narration_ms=100)]
    seg=[dict(narration_in=0,narration_out=10000,master_in=0,master_out=10000)]
    for mode,expected in [('cue',(0,10000)),('first_half',(0,5000)),('second_half',(5000,10000))]:
        w=po._cue_windows(m,b,seg,{**po.DEFAULTS,'timing':mode},[])[0]
        assert (w['start_ms'],w['end_ms'])==expected

def test_context_protects_evidence():
    b=[dict(number=1,start_ms=0,end_ms=4000,text='Jane Example was young'),dict(number=2,start_ms=4000,end_ms=8000,text='Police searched for Jane Example')]
    m=[dict(cue=i,person_id='p',name='Jane Example',said='Jane Example',narration_ms=(i-1)*4000+100) for i in (1,2)]
    seg=[dict(narration_in=0,narration_out=8000,master_in=0,master_out=8000)]
    kept,skipped=po.contextual_mentions({},m,b,seg,[],[dict(id='p',show=True)],'contextual')
    assert [x['cue'] for x in kept]==[1]
    assert skipped[0]['cue']==2
