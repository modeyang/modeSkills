---
name: manus
description: This skill enables integration with Manus API for long-running AI tasks, document analysis, and multi-step workflows. Use this skill when working with asynchronous AI processing, file management, or complex agent workflows that require state tracking and progress monitoring.
---

# Manus

## Overview

This skill enables seamless integration with Manus API, a stateful AI platform designed for long-running tasks that require asynchronous processing. Manus provides OpenAI SDK compatibility, allowing you to use familiar OpenAI Python SDK patterns while benefiting from Manus's advanced task management, file handling, and multi-turn conversation capabilities.

The platform handles heavy lifting while you track progress asynchronously, making it perfect for automation, research, document analysis, and complex applications requiring persistent state management.

## Structuring This Skill

This skill uses a **Task-Based structure** with workflow guidance for common operations.

**Rationale**: Manus offers distinct capabilities (task creation, file management, multi-turn conversations, project organization) that can be applied independently or combined. A task-based structure allows users to quickly find relevant operations while providing comprehensive workflow examples for complex scenarios.

---

## Core Capabilities

### 1. Task Creation and Management

Manus allows you to create and manage AI tasks that run asynchronously. Each task receives a unique ID for tracking and progresses through states: `running`, `pending`, `completed`, or `error`.

**Task States**:
- **running**: Agent is actively working on the request
- **pending**: Agent paused, waiting for user input (common in interactive sessions)
- **completed**: Task finished successfully with full results available
- **error**: Task could not be completed due to an error

**When to use**:
- Long-running AI processing tasks
- Document analysis requiring extended processing time
- Research tasks needing structured output
- Any asynchronous workflow requiring state tracking

**Basic Task Creation**:
```python
from openai import OpenAI

client = OpenAI(
    base_url="https://api.manus.im",
    api_key="**",  # Placeholder value
    default_headers={
        "API_KEY": "your-api-key"  # Actual Manus API key
    },
)

response = client.responses.create(
    input=[{
        "role": "user",
        "content": [{
            "type": "input_text",
            "text": "What is the color of the sky?"
        }]
    }],
    extra_body={
        "task_mode": "agent",
        "agent_profile": "manus-1.6",
    },
)
```

**Polling for Task Completion**:
```python
import time

task_id = response.id

while True:
    time.sleep(5)  # Wait 5 seconds between checks
    task_update = client.responses.retrieve(response_id=task_id)
    current_status = task_update.status

    print(f"Current status: {current_status}")

    if task_update.status in ["completed", "error"]:
        break

print("Task is no longer running.")
print(task_update)
```

### 2. File Management

Manus provides a dedicated Files API for managing file uploads separately from task creation. This is useful for reusing files across multiple tasks or pre-uploading large files.

**Supported File Types**:
- **Documents**: PDF, DOCX, TXT, MD
- **Spreadsheets**: CSV, XLSX
- **Code**: JSON, YAML, Python, JavaScript, and more
- **Images**: PNG, JPEG/JPG, GIF, WebP

**When to use**:
- Processing large documents that need multiple analysis passes
- Reusing files across different tasks
- Preparing files for batch processing
- Working with document-based workflows

**Uploading Files**:
```python
import requests

# Step 1: Create file record and get upload URL
file_record = client.post(
    "/files",
    body={"filename": "document.pdf"},
    cast_to=FileCreate
)

print(f"File ID: {file_record.id}")
print(f"Upload URL: {file_record.upload_url}")

# Step 2: Upload file content
pdf_response = requests.get("https://example.com/document.pdf")
upload_response = requests.put(file_record.upload_url, data=pdf_response.content)
upload_response.raise_for_status()

print("File uploaded successfully")
```

**File Status Tracking**:
Files progress through states:
- **pending**: File record created, waiting for upload
- **uploaded**: File successfully uploaded and ready to use
- **deleted**: File removed (manually or after 48 hours)

**Important Notes**:
- Presigned upload URLs expire in **3 minutes** for security
- Uploaded files are automatically deleted after **48 hours**
- Reference files in tasks before expiration

**Using Uploaded Files in Tasks**:
```python
response = client.responses.create(
    input=[{
        "role": "user",
        "content": [
            {"type": "input_text", "text": "Summarize this document."},
            {"type": "input_file", "file_id": "file-abc123xyz"},
        ],
    }],
    extra_body={"task_mode": "agent", "agent_profile": "manus-1.6"},
)
```

### 3. Working with Content

Manus supports multiple content input types for flexible task creation:

**Text Input**:
Simple text-based queries using `input_text` type.

**Files**:
Include various file types via:
- File ID (referencing pre-uploaded files)
- Public URL (accessing files from web)
- Base64 Upload (encoding and uploading private files directly)

**Images**:
Visual analysis support via:
- Public URLs for web-accessible images
- Base64 Upload for private images with proper MIME type prefix

**When to use**:
- Document summarization and analysis
- Image understanding and description
- Multi-modal tasks combining text, images, and files
- Content extraction and interpretation

**Multi-modal Task Example**:
```python
response = client.responses.create(
    input=[{
        "role": "user",
        "content": [
            {"type": "input_text", "text": "What's in this image?"},
            {"type": "input_image", "image_url": "https://example.com/image.jpg"},
            {"type": "input_file", "file_id": "file-abc123xyz"},
        ],
    }],
    extra_body={"task_mode": "agent", "agent_profile": "manus-1.6"},
)
```

### 4. Multi-turn Conversations

Build sophisticated workflows by continuing conversations across multiple requests. The agent remembers previous context, uploaded files, and intermediate results across conversation turns.

**Context Preservation**:
- Previous conversation messages
- Uploaded files from previous turns
- Intermediate results and analysis
- Enables complex multi-step reasoning

**When to use**:
- Interactive analysis requiring follow-up questions
- Iterative document processing
- Complex research with multiple clarification steps
- Workflow refinement based on intermediate results

**Continuing Conversations**:
```python
# Initial request
response = client.responses.create(
    input=[{
        "role": "user",
        "content": [{"type": "input_text", "text": "Analyze this report"}],
    }],
    extra_body={"task_mode": "agent", "agent_profile": "manus-1.6"},
)

response_id = response.id

# Continue conversation with follow-up
followup = client.responses.create(
    input=[{
        "role": "user",
        "content": [{"type": "input_text", "text": "Provide more detailed analysis"}],
    }],
    previous_response_id=response_id,  # Links to previous conversation
    extra_body={"task_mode": "agent", "agent_profile": "manus-1.6"},
)
```

**Alternative Approach**:
```python
# Using task_id in extra_body instead
followup = client.responses.create(
    input=[{
        "role": "user",
        "content": [{"type": "input_text", "text": "Continue analysis"}],
    }],
    extra_body={
        "task_id": response_id,  # Reference original task
        "task_mode": "agent",
        "agent_profile": "manus-1.6",
    },
)
```

**Important**: Use **either** `previous_response_id` **or** `task_id`, but not both in the same request.

### 5. Projects

Projects allow you to organize tasks and apply consistent instructions across multiple tasks. When you assign a task to a project, the project's instruction is automatically applied to all tasks created within it.

**When to use**:
- Applying consistent instructions to multiple tasks
- Organizing related tasks under shared parameters
- Team collaboration with standardized workflows
- Maintaining consistency across task batches

**Creating Tasks in Projects**:
```python
response = client.responses.create(
    input=[{
        "role": "user",
        "content": [{"type": "input_text", "text": "Analyze this quarterly report"}],
    }],
    extra_body={
        "task_mode": "agent",
        "agent_profile": "manus-1.6",
        "project_id": "proj_abc123",  # Assign to a project
    },
)
```

Manage projects via the Projects API to create and configure project-level instructions.

### 6. Task Filtering and Search

Find specific tasks using filtering and search capabilities.

**Available Filters**:
- By status (`running`, `completed`, `error`, `pending`)
- By search query (searching titles or content)
- By date range (created_before, created_after)
- Pagination (limit, after cursor, order direction)

**When to use**:
- Finding specific historical tasks
- Monitoring task completion status
- Auditing task history
- Retrieving tasks from specific time periods

**Filtering Examples**:
```python
# Filter by task status
response = client.get(
    "/v1/tasks?status=completed&status=running&limit=50",
    cast_to=object
)

# Search by title or content
response = client.get(
    "/v1/tasks?query=financial%20analysis&limit=20",
    cast_to=object
)

# Tasks from last 7 days
import time
week_ago = int(time.time()) - (7 * 24 * 60 * 60)
response = client.get(
    f"/v1/tasks?created_after={week_ago}&limit=50",
    cast_to=object
)
```

**Pagination Handling**:
```python
all_tasks = []
after_cursor = None

while True:
    url = f"/v1/tasks?limit=50&order=desc"
    if after_cursor:
        url += f"&after={after_cursor}"

    response = client.get(url, cast_to=TaskList)
    all_tasks.extend(response.data)

    if not response.has_more:
        break

    after_cursor = response.last_id

print(f"Total tasks: {len(all_tasks)}")
```

### 7. Sharing and Visibility

Control task visibility and sharing options.

**Public Sharing**:
Make tasks accessible to others using shareable links. Only enable for non-sensitive content.

**Task Visibility**:
Control which tasks appear in your workspace using `hide_in_task_list`. Useful for automated workflows.

**When to use**:
- Sharing analysis results with team members
- Creating public task links for collaboration
- Hiding automated tasks from workspace to reduce clutter
- Controlling task visibility for different use cases

**Creating Shareable Tasks**:
```python
response = client.responses.create(
    input=[{
        "role": "user",
        "content": [{"type": "input_text", "text": "Research report"}],
    }],
    extra_body={
        "task_mode": "agent",
        "agent_profile": "manus-1.6",
        "create_shareable_link": True,  # Enable public access
    },
)

share_url = response.metadata.get('share_url')
print(f"Share with others: {share_url}")
```

**Creating Hidden Tasks**:
```python
response = client.responses.create(
    input=[{
        "role": "user",
        "content": [{"type": "input_text", "text": "Automated process"}],
    }],
    extra_body={
        "task_mode": "agent",
        "agent_profile": "manus-1.6",
        "hide_in_task_list": True,  # Won't appear in your workspace
    },
)
```

---

## Common Workflows

### Workflow 1: Document Analysis Pipeline

**Scenario**: Analyze a large PDF document, extract key points, and generate a summary report.

```python
# Step 1: Upload the document
file_record = client.post(
    "/files",
    body={"filename": "annual_report.pdf"},
    cast_to=FileCreate
)

# Step 2: Upload content
pdf_response = requests.get("https://example.com/annual_report.pdf")
requests.put(file_record.upload_url, data=pdf_response.content)

# Step 3: Create analysis task
response = client.responses.create(
    input=[{
        "role": "user",
        "content": [
            {"type": "input_text", "text": "Analyze this document and provide a comprehensive summary."},
            {"type": "input_file", "file_id": file_record.id},
        ],
    }],
    extra_body={
        "task_mode": "agent",
        "agent_profile": "manus-1.6",
        "create_shareable_link": True,
    },
)

# Step 4: Poll for completion
while True:
    time.sleep(5)
    task_update = client.responses.retrieve(response_id=response.id)
    if task_update.status == "completed":
        print("Analysis complete!")
        print(task_update.output)
        break
```

### Workflow 2: Image Analysis with Follow-up

**Scenario**: Analyze an image, ask follow-up questions, and generate a detailed report.

```python
# Step 1: Initial image analysis
response = client.responses.create(
    input=[{
        "role": "user",
        "content": [
            {"type": "input_text", "text": "Describe this chart in detail."},
            {"type": "input_image", "image_url": "https://example.com/chart.png"},
        ],
    }],
    extra_body={"task_mode": "agent", "agent_profile": "manus-1.6"},
)

# Step 2: Follow-up question
followup = client.responses.create(
    input=[{
        "role": "user",
        "content": [{"type": "input_text", "text": "What does the data suggest about Q4 trends?"}],
    }],
    previous_response_id=response.id,
    extra_body={"task_mode": "agent", "agent_profile": "manus-1.6"},
)
```

### Workflow 3: Batch Document Processing

**Scenario**: Process multiple documents and apply consistent analysis parameters.

```python
# Step 1: Create a project for consistency
project_id = create_project("Document Analysis Project")

# Step 2: Upload all documents
document_ids = []
for filename in ["doc1.pdf", "doc2.pdf", "doc3.pdf"]:
    file_record = upload_file(filename)
    document_ids.append(file_record.id)

# Step 3: Create tasks for each document
for doc_id in document_ids:
    client.responses.create(
        input=[{
            "role": "user",
            "content": [
                {"type": "input_text", "text": "Extract key insights and summarize"},
                {"type": "input_file", "file_id": doc_id},
            ],
        }],
        extra_body={
            "task_mode": "agent",
            "agent_profile": "manus-1.6",
            "project_id": project_id,
        },
    )
```

---

## Resources

This skill includes reference documentation for detailed API information.

### references/api_reference.md

Contains complete Manus API documentation including:
- Full endpoint reference
- Request/response formats
- Error handling guidelines
- Advanced features and options

**When to reference**:
- Looking up specific API parameters
- Understanding error codes
- Exploring advanced features
- Validating API usage

**Load this reference when**: You need detailed API specification beyond what's covered in this SKILL.md. Use grep patterns to find relevant sections:
- `grep -n "file_management" references/api_reference.md`
- `grep -n "pagination" references/api_reference.md`

---

## Best Practices

### API Key Management
- Store API keys in environment variables, never hardcode in code
- Use different API keys for development and production
- Rotate API keys regularly for security

### Task Management
- Save important task IDs for tracking
- Use appropriate polling intervals (5-10 seconds recommended)
- Handle task failures gracefully
- Delete completed tasks you no longer need

### File Handling
- Upload files before creating tasks when reusing them
- Monitor file expiration times (48 hours)
- Clean up unnecessary files to save storage
- Use file IDs instead of base64 for large files

### Performance Optimization
- Use `manus-1.6-lite` for simple tasks
- Use `manus-1.6` for general tasks
- Use `manus-1.6-max` for complex analysis
- Batch similar operations when possible

### Error Handling
- Always check task status before accessing results
- Implement retry logic for failed uploads
- Log errors with task IDs for debugging
- Handle network timeouts appropriately

### Security Considerations
- Only enable `create_shareable_link` for non-sensitive content
- Be mindful of information you're sharing publicly
- Use secure HTTPS connections for all API calls
- Validate file sources before processing

---

## Agent Profiles

Manus provides different agent profiles optimized for various task types:

| Profile | Use Case | Description |
|---------|-----------|-------------|
| `manus-1.6-lite` | Simple queries | Fast processing for straightforward tasks |
| `manus-1.6` | General purpose | Balanced performance for most tasks |
| `manus-1.6-max` | Complex analysis | Maximum capability for intensive tasks |

Select the appropriate profile based on task complexity and performance requirements.

---

## Troubleshooting

### Common Issues

**Issue**: Task stuck in `running` state
- **Solution**: Verify API key is valid, check network connectivity, ensure task ID is correct

**Issue**: File upload fails
- **Solution**: Check upload URL expiration (3 minutes), ensure file size is within limits, verify MIME type

**Issue**: Task fails with error status
- **Solution**: Review error message in response metadata, check input format, verify agent profile compatibility

**Issue**: Cannot retrieve task results
- **Solution**: Ensure task is completed, not just running, check response ID matches

### Debug Mode

Enable verbose logging to diagnose issues:
```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

---

## Integration Examples

### Webhook Integration

Set up webhooks for real-time task updates:
- Create webhook endpoint in your application
- Configure webhook URL in Manus dashboard
- Receive task status updates without polling

### Automation Workflows

Combine Manus with other tools:
- Trigger Manus tasks from web applications
- Process results with downstream systems
- Integrate with cloud storage for file handling
- Connect with notification systems for alerts

---

## Quick Reference

### Installation
```bash
pip install openai==1.100.2
```

### Client Initialization
```python
from openai import OpenAI

client = OpenAI(
    base_url="https://api.manus.im",
    api_key="**",
    default_headers={"API_KEY": "your-api-key"},
)
```

### Basic Task Creation
```python
response = client.responses.create(
    input=[{
        "role": "user",
        "content": [{"type": "input_text", "text": "Your task here"}],
    }],
    extra_body={"task_mode": "agent", "agent_profile": "manus-1.6"},
)
```

### Task Polling
```python
while client.responses.retrieve(response_id=task_id).status == "running":
    time.sleep(5)
```

### File Upload
```python
file_record = client.post("/files", body={"filename": "file.pdf"}, cast_to=FileCreate)
requests.put(file_record.upload_url, data=file_content)
```

### Using Files in Tasks
```python
client.responses.create(
    input=[{
        "role": "user",
        "content": [
            {"type": "input_text", "text": "Analyze this file"},
            {"type": "input_file", "file_id": file_record.id},
        ],
    }],
    extra_body={"task_mode": "agent", "agent_profile": "manus-1.6"},
)
```

---

**Skill Version**: 1.0.0
**Last Updated**: 2025-01-13
**Manus API Version**: Compatible with OpenAI SDK v1.100.2
