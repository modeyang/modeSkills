# Tweet Extraction and Summarization

Extract X (Twitter) content, generate structured summary, and save as Markdown file using chrome-devtools MCP tools.

## Command: /tweet-s $ARGUMENTS

Extracts tweet content from the provided URL, generates a structured Markdown summary, and saves it to the AwesomeX directory.

## Tweet URL: $ARGUMENTS

## Workflow

### 1. **Validate URL and Set Up Task Tracking**
   - Validate the tweet URL format (x.com or twitter.com)
   - Create todo list to track extraction progress
   - Prepare file naming and directory structure

### 2. **Extract Tweet Content**
   - Use `bird-cli` to extract tweet data in JSON format
   - Extract tweet text, author, timestamp, and engagement metrics
   - **Extract media URLs** (images, videos, GIFs) from tweet
   - **Download images** to temporary directory for documentation
   - Extract replies if accessible (note: may require login)
   - Record extraction results and any access limitations

### 3. **Generate Structured Summary**
   - Use Sequential MCP for comprehensive content analysis
   - **CRITICAL**: All output must be in Chinese (中文)
   - Generate Markdown with required sections:
     * # Tweet Title (auto-generated from content, in Chinese)
     * ## Original Tweet Points
     * ## Top Replies Summary (with login status note)
     * ## Information Extraction (3-5 key insights)
     * ## Actionable Suggestions (if applicable)
   - Maintain objective, concise, high-density style
   - Ensure all analysis, insights, and suggestions are written in Chinese

### 4. **Save Markdown File**
   - Generate filename: `<date>_<content-title>_<author>.md`
   - Sanitize filename (remove/replace special characters)
   - Default save path: `/Users/yanggenxing/Documents/Obsidian Vault/DiaryAI/AwesomeX/`
   - Write file and verify successful save

### 5. **Return Results**
   - Output saved file path
   - Report extraction status (success/failure with reason)
   - Note any access restrictions (e.g., login required for replies)

## Implementation Details

### Expected Output Format
```markdown
# Tweet Title: [Auto-generated from content in Chinese]

## Original Tweet Points
**Author**: [Name] (@username)
**Time**: [Timestamp]
**Source**: [Quoted tweets if any]
**Metrics**: [Views/Reposts/Likes/Bookmarks]

[Structured tweet content with sections in Chinese...]

## 推文图片/媒体
**媒体数量**: [X 张图片/Y 个视频]

### 图片列表
1. ![图片 1](本地路径或 URL)
   - 尺寸: [宽 x 高]
   - 描述: [从 alt 文本提取或自动生成]

2. ![图片 2](本地路径或 URL)
   - 尺寸: [宽 x 高]
   - 描述: [从 alt 文本提取或自动生成]

[所有图片均已下载并嵌入文档中]

## Top Replies Summary
[First 3 top replies in Chinese, if accessible]

## Information Extraction (3-5 Key Insights in Chinese)

### Insight 1: [Main point in Chinese]
### Insight 2: [Main point in Chinese]
### Insight 3: [Main point in Chinese]

## Actionable Suggestions
[Practical recommendations based on content in Chinese]
```

**Note**: All sections must be written in Chinese, including analysis, insights, and recommendations.

### Error Handling
- **Invalid URL**: Return "Error: Invalid X/Twitter URL format"
- **Network Error**: Return "Error: Unable to access tweet (network issue)"
- **Content Not Found**: Return "Error: Tweet not found or deleted"
- **Login Required**: Note that replies require login, continue with main tweet
- **File System Error**: Return "Error: Unable to save file [reason]"

### File Naming Sanitization
- Replace spaces with underscores
- Remove special characters: /\:*?"<>
- Limit filename length to 255 characters
- Format: YYYY-MM-DD_Title_Author.md

### Tool Dependencies
- **bird-cli** (required) - Extract tweet data with media URLs
- Sequential thinking MCP (for analysis)
- TodoWrite (for task tracking)
- Bash/Write tools (for file operations and image download)
- Read tool (for embedding images in documentation)

## Example Usage

```bash
/tweet-s https://x.com/0xbisc/status/1998043497572757799
```

Expected output:
```
✅ Tweet extracted successfully!
📊 Extraction Results: [Summary...]
📁 Saved to: /Users/yanggenxing/Documents/Obsidian Vault/AwesomePrompt/AwesomeX/2025-12-09_Gemini3-UI设计提示词策略_0xbisc.md
```

**Language Requirement**: The generated Markdown file will contain all analysis, insights, and recommendations in Chinese, regardless of the original tweet's language.

## Notes

- The command uses bird-cli for reliable tweet data extraction with media information
- **All images are downloaded and embedded** in the generated Markdown file
- Images are saved to a subdirectory alongside the Markdown file for easy reference
- Reply extraction may be limited due to login requirements (clearly documented)
- Generated summaries use Sequential MCP for high-quality analysis
- Task progress is tracked via TodoWrite for transparency
- File operations use absolute paths for safety
- Media types supported: jpg, jpeg, png, webp, gif, mp4, mov

## Media Handling

### Image Processing
1. Extract all image URLs from tweet JSON data
2. Download images to `images/` subdirectory next to the Markdown file
3. Embed images using standard Markdown syntax: `![alt text](images/filename.ext)`
4. Include image metadata (dimensions, type) in the documentation

### Video Handling
1. Extract video URLs and thumbnails
2. Embed thumbnail images with video source link
3. Note video duration and format information

### File Organization
```
/Users/yanggenxing/Documents/Obsidian Vault/DiaryAI/AwesomeX/
├── YYYY-MM-DD_Title_Author.md
└── images/
    ├── image_1.jpg
    ├── image_2.png
    └── ...
```
