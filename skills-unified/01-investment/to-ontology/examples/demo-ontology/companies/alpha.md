---
company_id: demo-alpha
name: 示例感知科技
ticker: DEMO-A
chain_nodes: [demo.sense.vision]
chain_adjacent: [demo.compute.controller]
exposures:
  - business_id: demo-vision-module
    node: demo.sense.vision
    role: direct
    facets: ['form:box']
    commercial: 在售
    revenue_disclosed: 未知
    evidence: [extracted/demo-alpha-vision.md]
    as_of: '2026-01-01'
    verification_status: unverified
  - business_id: demo-controller-service
    node: demo.compute.controller
    role: adjacent
    facets: ['form:box']
    commercial: 验证
    revenue_disclosed: 未知
    evidence: [extracted/demo-alpha-vision.md]
    as_of: '2026-01-01'
    verification_status: unverified
---
合成公司，仅供示例。
