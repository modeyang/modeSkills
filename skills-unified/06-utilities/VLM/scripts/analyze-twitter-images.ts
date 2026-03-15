import ZAI from 'z-ai-web-dev-sdk';
import fs from 'fs';
import path from 'path';

async function analyzeImage(imagePath: string, prompt: string) {
	try {
		const zai = await ZAI.create();
		
		// Read image and convert to base64
		const imageBuffer = fs.readFileSync(imagePath);
		const base64Image = imageBuffer.toString('base64');
		const mimeType = imagePath.endsWith('.png') ? 'image/png' : 'image/jpeg';
		
		const messages = [
			{
				role: 'user',
				content: [
					{ type: 'text', text: prompt },
					{ 
						type: 'image_url', 
						image_url: { 
							url: `data:${mimeType};base64,${base64Image}` 
						} 
					}
				]
			}
		];
		
		const response = await zai.chat.completions.createVision({
			model: 'glm-4.6v',
			messages,
			thinking: { type: 'disabled' }
		});
		
		return response.choices?.[0]?.message?.content;
	} catch (err: any) {
		return `Error: ${err.message}`;
	}
}

async function main() {
	const imagesDir = '/tmp/twitter-dmjk-images';
	const outputDir = '/tmp/twitter-dmjk-analysis';
	
	// Create output directory
	if (!fs.existsSync(outputDir)) {
		fs.mkdirSync(outputDir, { recursive: true });
	}
	
	// Key images to analyze (tweet IDs)
	const keyImages = [
		'2032834994880868645', // 霍尔木兹海峡船舶追踪
		'2031965602236284941', // 风电异动原因
		'2032759242168652162', // 月之暗面融资
		'2032292018945425781', // 字节跳动马来西亚 AI 中心
		'2032060197997592853', // 中国拒绝战略石油储备
		'2032415699399025049', // 中石化削减原油加工
		'2032059938152030556', // 印度要求中国出口尿素
	];
	
	const prompt = `请详细分析这张图片：
1. 图片类型（新闻截图/数据图表/照片/推文截图等）
2. 图片中的所有文字内容（完整 OCR）
3. 任何数据、数字、图表信息
4. 来源/媒体标识（如路透、彭博、华尔街日报等）
5. 核心信息总结

请用中文回答，格式清晰。`;
	
	console.log(`开始分析 ${keyImages.length} 张关键图片...\n`);
	
	for (const imageId of keyImages) {
		const imagePath = path.join(imagesDir, `${imageId}.jpg`);
		
		if (!fs.existsSync(imagePath)) {
			console.log(`❌ 图片不存在：${imageId}.jpg`);
			continue;
		}
		
		console.log(`🔍 分析：${imageId}.jpg`);
		const result = await analyzeImage(imagePath, prompt);
		
		// Save result
		const outputFile = path.join(outputDir, `${imageId}.txt`);
		fs.writeFileSync(outputFile, result);
		
		console.log(`✅ 已保存：${outputFile}\n`);
		console.log(`--- 内容摘要 ---`);
		console.log(result.substring(0, 300) + '...\n');
		console.log('================\n');
	}
	
	console.log('分析完成！');
}

main();
