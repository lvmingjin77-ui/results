from pathlib import Path
import pandas as pd,zipfile
root=Path(__file__).resolve().parent
file=root/'PosTR_13_windows.xlsx'
names={'gpt':'GPT-5.4-mini','deepseek':'DeepSeek','qwen':'Qwen','grok':'Grok','kimi':'Kimi'}
with pd.ExcelWriter(file,engine='xlsxwriter') as writer:
 b=writer.book
 def fmt(**kw):return b.add_format({'font_name':'Microsoft YaHei','valign':'vcenter',**kw})
 title=fmt(bg_color='#16324A',font_color='white',bold=True,font_size=13)
 hdr=fmt(bg_color='#16716C',font_color='white',bold=True)
 note=fmt(bg_color='#EAF1F5',font_color='#294563')
 num=fmt(num_format='0.000"%"')
 gap=fmt(num_format='+0.000;-0.000;0.000')
 for w in ['main','later','long']:
  sh=b.add_worksheet(w.title());sh.hide_gridlines(2);sh.freeze_panes(5,2)
  sh.set_column(0,19,16,num);sh.set_column(0,0,18,fmt());sh.set_column(2,2,10,fmt());sh.set_column(3,3,21,fmt());sh.set_column(5,6,15,gap)
  sh.merge_range(0,0,0,8,w.title()+'    /    八股平均累计收益 · PosTR 13',title);sh.set_row(0,32)
  sh.merge_range(1,0,1,8,'均值行先按方法跨模型平均再排名。差距 = PosTR − 最强对照。按未舍入值计算。单边成本 5 bp。',note)
  sh.merge_range(2,0,2,8,'开发拟合直接优化了排名。'+('Long 是冻结实验的训练窗口，仅有两模型。' if w=='long' else '冻结组只在 Long 拟合权重，整体设计已看过这些窗口。'),note)
  row=3
  for mode in ['开发拟合','Long冻结']:
   if w=='long' and mode=='Long冻结':continue
   for c in ['returns','close']:
    v=pd.read_csv(root/f'{c}_{mode}.csv').query('w==@w').set_index('m').drop(columns=['idx','w'])
    v=v.loc[[m for m in names if m in v.index]].rename(index=names)
    v.loc['均值']=v.mean()
    a=v.drop(columns='Full')
    out=pd.DataFrame({'模型':v.index,'PosTR':v.Full,'排名':1+a.gt(v.Full,axis=0).sum(axis=1),'最强对照':a.idxmax(axis=1),'对照收益':a.max(axis=1),'差距 pp':v.Full-a.max(axis=1),'较行情 pp':v.Full-v.Market}).join(a)
    assert len(a.columns)==14
    if c=='returns':print(w,mode,out.iloc[:,:7].round(3).to_string(index=False))
    sh.merge_range(row,0,row,8,mode+'  /  '+('次开' if c=='returns' else '收盘'),title);sh.set_row(row,24)
    sh.write_row(row+1,0,out.columns.tolist(),hdr)
    for i,line in enumerate(out.values):sh.write_row(row+2+i,0,list(line))
    for op,color in [('>','#D7F3E5'),('<','#FBE4DE')]:
     sh.conditional_format(row+2,5,row+1+len(out),6,dict(type='cell',criteria=op,value=0,format=fmt(bg_color=color)))
    row+=len(out)+3
with zipfile.ZipFile(file) as z:
 assert z.testzip() is None and len([s for s in z.namelist() if s.startswith('xl/worksheets/sheet')])==3
