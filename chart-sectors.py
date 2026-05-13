import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import numpy as np

# Find Chinese font
fonts = [f for f in fm.findSystemFonts() if 'simhei' in f.lower() or 'simsun' in f.lower() or 'microsoft yahei' in f.lower() or 'msyh' in f.lower() or 'noto' in f.lower()]
chinese_font = fonts[0] if fonts else None

if chinese_font:
    prop = fm.FontProperties(fname=chinese_font)
    plt.rcParams['font.family'] = prop.get_name()
else:
    plt.rcParams['font.family'] = 'sans-serif'
plt.rcParams['axes.unicode_minus'] = False

fig, axes = plt.subplots(1, 2, figsize=(14, 6))

# Chart 1: Top gainers
gainers = ['燃料电池', '集成电路制造', '体育', '图片媒体', '锂', '模拟芯片设计', '能源金属', '半导体设备', '半导体', '风电整机']
gains = [9.46, 6.56, 6.43, 5.21, 5.13, 4.63, 3.80, 3.43, 3.40, 3.11]
bars1 = axes[0].barh(range(len(gainers)), gains, color='#e74c3c', alpha=0.85)
axes[0].set_yticks(range(len(gainers)))
axes[0].set_yticklabels(gainers, fontsize=10)
axes[0].invert_yaxis()
axes[0].set_title('📈 涨幅居前板块 (%)', fontsize=13, fontweight='bold')
for i, (v, bar) in enumerate(zip(gains, bars1)):
    axes[0].text(v + 0.1, bar.get_y() + bar.get_height()/2, f'+{v}%', va='center', fontsize=9)

# Chart 2: Top losers
losers = ['蓄电池', '玻纤制造', '房地产服务', '餐饮', '光伏发电', '氮肥', '火力发电', '酒店餐饮', '通信线缆', '普钢']
losses = [-5.45, -3.22, -2.83, -2.56, -2.56, -2.44, -2.37, -2.33, -2.32, -2.14]
bars2 = axes[1].barh(range(len(losers)), losses, color='#2ecc71', alpha=0.85)
axes[1].set_yticks(range(len(losers)))
axes[1].set_yticklabels(losers, fontsize=10)
axes[1].invert_yaxis()
axes[1].set_title('📉 跌幅居前板块 (%)', fontsize=13, fontweight='bold')
for i, (v, bar) in enumerate(zip(losses, bars2)):
    axes[1].text(v - 0.5, bar.get_y() + bar.get_height()/2, f'{v}%', va='center', fontsize=9, ha='right')

plt.tight_layout()
plt.savefig(r'C:\Users\Lenovo\Documents\Obsidian Vault\assets\2026-05-market-sectors.png', dpi=150, bbox_inches='tight')
print(f"Chart saved: {imgsize}")
