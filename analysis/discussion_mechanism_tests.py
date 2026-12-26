"""Decision-level tests behind the Discussion chapter. Usage (from repo root): python analysis/discussion_mechanism_tests.py {passenger|cargo|maritime}
Only decisions of the analysis period (FIRST_YEAR to 2050) are counted."""
import sys
import glob
import numpy as np, pandas as pd
from transport_energy import FIRST_YEAR
CASES={'AN-Mix':'technologiemix-risk-neutral','AN-Elec':'fokusstrom-risk-neutral','AN-H2':'fokush2-risk-neutral',
'AN-LowDem':'nachfrageniedrig-risk-neutral','AN-HighDem':'hohenachfrage-risk-neutral','AN-ExPol':'aktuellepolitiken-risk-neutral',
'WC-mean':'worstcasemean-risk-averse','WC-ES':'worstcasetailrisk-risk-averse'}
SECT={'passenger':'passenger','cargo':'cargo','maritime':'maritime-cargo'}
def path(s,c): return f'data/output/baseline-{SECT[s]}-transition-{CASES[c]}/'
def fam(t):
    t=str(t).split('::')[0]
    for k in ['drop_in_saf','e_kerosene','efficient_turbofan','hybrid_electric','hydrogen','kerosene','marine_diesel','biofuel','ammonia','lng','methanol','wind_assist','hybrid','battery']:
        if k in t: return k
    return t
def load(s,c):
    f=pd.read_csv(glob.glob(path(s,c)+'*robust_frontier.csv')[0],usecols=['year','asset_id','operator_name','segment','action','candidate_technology','scenario_id','candidate_npv','selected_flag'])
    f=f[f.year>=FIRST_YEAR].copy()
    f['cand']=f.candidate_technology+np.where(f.action=='continue_current','::continue','')
    f['asset_id']=f.asset_id.astype(str)
    return f
def fleet(s,c):
    f=pd.read_csv(path(s,c)+'aircraft.csv',low_memory=False)
    f['fam']=f.current_technology.map(fam); return f

# --- 1. belief collapse, regret, conversion delay, spreads
s=sys.argv[1]
P=pd.read_csv('data/input/baseline-cargo-transition-worstcasemean-risk-averse/ambiguity_probabilities.csv').set_index('scenario_id')
B={'AN-Mix':'B_Technologiemix','AN-Elec':'B_FokusStrom','AN-H2':'B_FokusH2','AN-LowDem':'B_NachfrageNiedrig','AN-HighDem':'B_HoheNachfrage','AN-ExPol':'B_AktuellePolitiken'}
foss={'passenger':'kerosene','cargo':'kerosene','maritime':'marine_diesel'}[s]
K=['operator_name','asset_id','year']; out=[]
p=lambda *a: out.append(' '.join(map(str,a)))
p('#####',s)
W={};S={};dup={}
for c in CASES:
    f=load(s,c); f['g']=f.groupby(K+['cand','scenario_id']).cumcount(); dup[c]=(f.g>0).sum()
    f=f[f.g==0]
    W[c]=f.pivot_table(index=K+['cand'],columns='scenario_id',values='candidate_npv').dropna()
    S[c]=f[f.selected_flag].drop_duplicates(K).set_index(K).cand
p('duplicate rows',dup)
def ch(v): return v.groupby(level=[0,1,2]).idxmax().map(lambda x:x[3])
def agree(c,v,mask=None):
    h=ch(v); t=S[c].reindex(h.index); return round((h==t).mean()*100,2)
for c in B: p(c,'own-belief reproduces',agree(c,W[c]@P[B[c]].reindex(W[c].columns)))
for c in ['WC-mean','WC-ES']:
    w=W[c]; p(c,{k:agree(c,w@P[b].reindex(w.columns)) for k,b in B.items()},'pure maximin(min over pathways):',agree(c,w.min(axis=1)),'pure HighDem:',agree(c,w.hohenachfrage))
    sc=pd.read_csv(path(s,c)+'ambiguity_decision_scores.csv',usecols=['operator_name','asset_id','decision_year','decision_id','robust_expected_shortfall_npv','robust_worst_case_mean_npv'])
    sc.asset_id=sc.asset_id.astype(str); sc=sc.drop_duplicates(['operator_name','asset_id','decision_year','decision_id']).set_index(['operator_name','asset_id','decision_year','decision_id'])
    m=w.min(axis=1).rename_axis(sc.index.names); hd=(w@P['B_HoheNachfrage'].reindex(w.columns)).rename_axis(sc.index.names)
    j=sc.join(m.rename('m'),how='inner').join(hd.rename('hd')); tol=lambda a,b:(np.isclose(a,b,rtol=1e-6)).mean().round(4)
    p('   ES score == min over pathways:',tol(j.robust_expected_shortfall_npv,j.m),'| WC-mean score == HighDem-belief expectation:',tol(j.robust_worst_case_mean_npv,j.hd))
# nodes where worst pathway differs across candidates
w=W['WC-mean']; ww=w.idxmin(axis=1); p('nodes where all candidates share worst pathway:',round((ww.groupby(level=[0,1,2]).nunique()==1).mean(),4))
# minimax regret at the WC-mean nodes, conversion decisions
r=w.groupby(level=[0,1,2]).transform('max')-w; mr=ch(-r.max(axis=1)); wc=ch(w.min(axis=1)); wm=S['WC-mean'].reindex(wc.index) # the options worst-case mean actually chose
conv=lambda h:(~h.str.contains('continue')&(h.map(fam)!=foss)).sum()
p('belief WC-mean effectively uses: share of nodes per worst pathway of the chosen option', w.min(axis=1).pipe(lambda m: w.idxmin(axis=1)).loc[pd.MultiIndex.from_tuples([(*k,v) for k,v in wm.items()])].value_counts(normalize=True).round(3).to_dict())
p('nodes: conversions chosen by WC-mean',conv(wm),'maximin',conv(wc),'minimax-regret',conv(mr),'agreement regret/WC-mean',round((mr==wm).mean()*100,2))
a=w.idxmax(axis=1) # which pathway sets max regret of the WC-mean converting choice
q=wm[~wm.str.contains('continue')&(wm.map(fam)!=foss)]; ix=pd.MultiIndex.from_tuples([(*k,v) for k,v in q.items()])
p('pathway of max regret for WC-mean conversions',r.loc[ix].idxmax(axis=1).value_counts().to_dict(),'mean regret MEUR',(r.loc[ix].mean()/1e6).round(1).to_dict())
# conversion years
cy={}
for c in CASES:
    f=fleet(s,c) if s!='maritime' else None
    if f is None:
        f=pd.read_csv(path(s,c)+'aircraft.csv',low_memory=False)
        f['fam']=f.current_technology.map(fam)
    idc=[x for x in ('vessel_id','aircraft_id') if x in f and f[x].notna().any()][0]
    z=f[f.fam!=foss].groupby(['operator_name',idc]).year.min(); cy[c]=z; allk=f.groupby(['operator_name',idc]).year.min()
Y=pd.DataFrame(cy); Y=Y[Y['AN-Mix']>=FIRST_YEAR]; p('first year on alternative, delay vs AN-Mix (assets converting in the period under AN-Mix):',len(Y))
for c in CASES:
    d=(Y[c]-Y['AN-Mix']).dropna(); p('  ',c,'n',len(d),'mean delay',round(d.mean(),2),'| delayed assets',(d>0).sum(),'earlier',(d<0).sum(),'median delay if delayed',d[d>0].median(),'| converts in Mix not here',(Y['AN-Mix'].notna()&Y[c].isna()).sum())
# alt share spread: with and without ExPol
if True:
    A=pd.DataFrame({c:fleet(s,c).groupby('year').fam.apply(lambda x:(x!=foss).mean()*100) for c in CASES})
    five=[c for c in B if c!='AN-ExPol']
    p(pd.DataFrame({'spread6':A[list(B)].max(axis=1)-A[list(B)].min(axis=1),'spread5':A[five].max(axis=1)-A[five].min(axis=1),'mean6':A[list(B)].mean(axis=1),'mean5':A[five].mean(axis=1),'HighDem':A['AN-HighDem'],'WCm':A['WC-mean'],'WCes':A['WC-ES'],'ExPol':A['AN-ExPol']}).loc[[2030,2033,2034,2035,2036,2038,2040,2043,2044,2045,2046,2048,2050]].round(1).to_string())
print('\n'.join(out))

# --- 2. at AN-Mix conversions: new alternative vs new fossil, and vs keeping the incumbent
pd.set_option('display.width',250);pd.set_option('display.max_columns',20)
s=sys.argv[1]; K=['operator_name','asset_id','year']
foss={'passenger':'kerosene','cargo':'kerosene','maritime':'marine_diesel'}[s]
f=load(s,"AN-Mix").drop_duplicates(K+["cand","scenario_id"])
w=f.pivot_table(index=K+['cand'],columns='scenario_id',values='candidate_npv').dropna()
sel=f[f.selected_flag].drop_duplicates(K).set_index(K).cand
c=sel[~sel.str.contains('continue')&(sel.map(fam)!=foss)]
R=[]
for k,t in c.items():
    q=w.loc[k]; inv=q[~q.index.str.contains('continue')]; con=q[q.index.str.contains('continue')]
    fo=[i for i in inv.index if fam(i)==foss]
    for sc in w.columns:
        R.append((k[2],sc,fam(t),(q.loc[t,sc]-inv.loc[fo,sc].max())/1e6 if fo else np.nan,(q.loc[t,sc]-con[sc].max())/1e6 if len(con) else np.nan))
R=pd.DataFrame(R,columns='year sc tech vs_new_fossil vs_continue'.split())
print('###',s,'conversions',len(c),'early-replacement (continue available)',int(R.vs_continue.notna().sum()/6))
g=R.groupby('sc'); print(pd.DataFrame({'win_vs_new_fossil%':g.vs_new_fossil.apply(lambda x:(x.dropna()>0).mean()*100),'med_vs_new':g.vs_new_fossil.median(),'win_vs_continue%':g.vs_continue.apply(lambda x:(x.dropna()>0).mean()*100),'med_vs_cont':g.vs_continue.median()}).round(2))
a=pd.read_csv(path(s,'AN-Mix')+'aircraft.csv',low_memory=False); a=a[a.year==2025]
ag=[x for x in a if 'age' in x and 'years' in x]; print('age 2025',len(a),a[ag].mean().to_dict(), 'build-based',(2025-a.build_year).mean() if 'build_year' in a else '')

# --- 3. how early replacements are, decision margins, WC-mean vs WC-ES 2050 differences
s=sys.argv[1];K=['operator_name','asset_id','year'];foss='marine_diesel' if s=='maritime' else 'kerosene'
for c in CASES:
    f=load(s,c).drop_duplicates(K+['cand','scenario_id']);sel=f[f.selected_flag].drop_duplicates(K).set_index(K).cand
    a=pd.read_csv(path(s,c)+'aircraft.csv',low_memory=False)
    i='vessel_id' if 'vessel_id' in a and a.vessel_id.notna().any() else 'aircraft_id'
    a['k']=a[i].astype(str); a['fam']=a.current_technology.map(fam)
    ry=a.drop_duplicates(['operator_name','k','year']).set_index(['operator_name','k','year'])
    q=sel[~sel.str.contains('continue')&(sel.map(fam)!=foss)]
    con=f[f.action=='continue_current'].drop_duplicates(K).set_index(K).index
    L=[(k[2],ry.replacement_year.get((k[0],k[1],k[2]-1),np.nan)-k[2],k in con) for k in q.index]
    L=pd.DataFrame(L,columns=['y','rem','early']);e=L[L.early]
    print(s,c,'conv',len(L),'early',len(e),'remaining life q',e.rem.value_counts().to_dict(),'n rem',e.rem.notna().sum(),'by period',{p:(int(len(g)),int(g.early.sum())) for p,g in L.groupby(pd.cut(L.y,[FIRST_YEAR-1,2035,2040,2045,2050]).astype(str))})
    # winner-runner-up under decision's own expected npv
    if c=='AN-Mix':
        sc=pd.read_csv(path(s,c)+'ambiguity_decision_scores.csv');n=sc.drop_duplicates(['operator_name','asset_id','decision_year','decision_id'])
        n=n.assign(asset_id=n.asset_id.astype(str)); v=n.sort_values('expected_npv',ascending=False).groupby(['operator_name','asset_id','decision_year']).expected_npv.apply(lambda x:(x.iloc[0]-x.iloc[1])/1e6 if len(x)>1 else np.nan)
        print(' margin all nodes',len(v),v.quantile([.1,.5,.9]).round(1).tolist()); 
        vq=v.reindex(pd.MultiIndex.from_tuples(q.index)); print(' margin conversions',vq.quantile([.1,.5,.9]).round(1).tolist())
        h=q[q.map(fam)=='hydrogen']; print(' hydrogen conv',len(h))
# by-asset 2050 tech differences WC
A,Bb=[pd.read_csv(path(s,c)+'aircraft.csv',low_memory=False).query('year==2050') for c in ['WC-mean','WC-ES']]
i='aircraft_id' if s!='maritime' else i
m=A.merge(Bb,on=['operator_name',i]); print('2050 WC assets',len(A),len(Bb),'matched',len(m),'differ',(m.current_technology_x.map(fam)!=m.current_technology_y.map(fam)).sum(), m[m.current_technology_x.map(fam)!=m.current_technology_y.map(fam)][['current_technology_x','current_technology_y']].values.tolist()[:5])
