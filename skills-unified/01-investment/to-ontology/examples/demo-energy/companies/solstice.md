---
company_id: energy-solstice
name: 合成储能公司
ticker: ENERGY-X
exposures:
  - business_id: synthetic-battery
    node: energy.store.battery
    role: direct
    facets: ['medium:electric', 'scale:site']
    commercial: 验证
    revenue_disclosed: 未知
    evidence: [extracted/synthetic-battery.md]
    as_of: '2026-01-01'
    verification_status: unverified
  - business_id: synthetic-dispatch
    node: energy.dispatch.manager
    role: adjacent
    facets: ['scale:site']
    commercial: null
    revenue_disclosed: 未知
    evidence: [extracted/synthetic-battery.md]
    as_of: '2026-01-01'
    verification_status: unverified
---
合成公司与业务，仅供示例。
