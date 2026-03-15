import ZAI from 'z-ai-web-dev-sdk';
import fs from 'fs';
import path from 'path';

async function main() {
	const inputFile = path.join(process.env.HOME || '', 'clawd', '交易之路.mp3');
	const outputFile = path.join(process.env.HOME || '', 'clawd', '交易之路_转录.md');

	console.log('音频文件:', inputFile);
	
	if (!fs.existsSync(inputFile)) {
		console.error(`音频文件未找到: ${inputFile}`);
		return;
	}

	const stats = fs.statSync(inputFile);
	console.log(`文件大小: ${(stats.size / 1024 / 1024).toFixed(2)} MB`);

	try {
		console.log('正在转录...');
		const zai = await ZAI.create();

		const audioBuffer = fs.readFileSync(inputFile);
		const file_base64 = audioBuffer.toString('base64');

		const result = await zai.audio.asr.create({ file_base64 });

		const transcription = result.text || JSON.stringify(result, null, 2);
		
		// 保存到文件
		const mdContent = `# 交易之路 - 音频转录

**转录时间**: ${new Date().toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })}

---

## 转录内容

${transcription}

---

*由 ASR Skill 自动转录*
`;
		
		fs.writeFileSync(outputFile, mdContent, 'utf-8');
		console.log('转录完成！');
		console.log('结果已保存到:', outputFile);
		console.log('\n--- 转录内容预览 ---\n');
		console.log(transcription.substring(0, 500) + (transcription.length > 500 ? '...' : ''));
	} catch (err: any) {
		console.error('转录失败:', err?.message || err);
	}
}

main();