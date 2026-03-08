const fs = require('fs');
const data = JSON.parse(fs.readFileSync('data/all_skills_with_cn.json', 'utf8'));

// 播客/音频处理/语音相关（排除科学转录）
const results = data.filter(skill => {
  const text = (skill.name + ' ' + skill.description + ' ' + (skill.description_cn || '')).toLowerCase();
  const isPodcast = /podcast|播客|audio|音频|voice|语音|speech|语音识别|whisper|说话人/.test(text);
  const isScientific = /rna|基因|转录组|单细胞/i.test(text);
  return isPodcast && (isScientific == false);
}).slice(0, 15);

console.log('=== 播客/音频处理相关技能 ===\n');
results.forEach((r, i) => {
  console.log((i+1) + '. ' + r.name);
  console.log('   作者: ' + r.author + ' | ⭐ ' + r.stars.toLocaleString() + ' | 🔀 ' + r.forks.toLocaleString());
  console.log('   描述: ' + (r.description_cn || r.description).substring(0, 150));
  console.log('');
});
console.log('共 ' + results.length + ' 个');
