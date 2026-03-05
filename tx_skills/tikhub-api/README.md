# TikHub API 抖音视频获取工具

## 简介

使用 TikHub.io 的 API 获取抖音用户视频数据。

## 注册账号

1. 访问 https://tikhub.io
2. 使用邀请码 `1wRL8eQk` 注册
3. 获取 API Key（注册后获得 $2 额度）

## 安装依赖

```bash
pip install requests
```

## 使用方法

### 设置 API Key

```bash
export TIKHUB_API_KEY='你的APIKey'
```

### 获取用户视频

```bash
python get_user_videos.py <sec_user_id>
```

### 获取用户信息

```bash
python get_user_videos.py <sec_user_id> --info
```

## 示例

```bash
# 设置 API Key
export TIKHUB_API_KEY='abc123...'

# 获取刘璐的投资笔记的视频
# sec_user_id: MS4wLjABAAAAxWvkJpL16BVeki4zgW2l_x-BoZM5k8L2W2Cn03yC760
python get_user_videos.py MS4wLjABAAAAxWvkJpL16BVeki4zgW2l_x-BoZM5k8L2W2Cn03yC760
```

## 注意事项

- 首次注册获得 $2 额度
- 额度用完需要充值
- API 请求会计入用量
