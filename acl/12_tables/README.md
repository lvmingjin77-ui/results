# PosTR 12 · 开发回放
[12 张表](PosTR_12.xlsx) · [数据与代码](PosTR_12.zip)

沿用第 11 轮原始面板与成本。Main、Later 五模型，Long 两模型。每角色每轮独立历史拟合；当轮与专业条件估计各半，以相邻专业材料特征距离的一半 v 衡量变化，向均匀分布收缩，保留系数 (1+v)/2。J 的同伴分摊作用于两端方向中点，I 沿用上一轮，统一尺度 2。表 11 的硬票对照说明材料权重本身即可制造额外抵消，不能以此证明模型信念演化。表 5 区分仅替换回答及同步替换材料。收盘与次开均保留，已有窗口参与选型，区间不作独立验证。

复算：解压后进入 PosTR_12，Python + numpy/pandas/xlsxwriter，设置 OPENBLAS_NUM_THREADS=1。依次运行 python -B run12.py main teams paired extra audit、python -B language12.py、python -B control.py、python -B tables12.py。model.py 与 revision.py 是探索代码，scan 和 rev 表为选型记录。
