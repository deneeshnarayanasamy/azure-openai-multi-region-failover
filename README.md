# Azure OpenAI Multi-Region Failover

[![Azure](https://img.shields.io/badge/Azure-OpenAI-0078D4?style=flat&logo=microsoft-azure)](https://azure.microsoft.com/en-us/products/cognitive-services/openai-service/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)

> **Production-ready implementation of multi-region failover for Azure OpenAI using Azure API Management (APIM) and Azure Front Door.**

Achieve **99.4% success rate** (up from 87.3%) with intelligent failover, circuit breakers, and streaming-aware policies. Based on real production experience handling **1M+ requests/day**.

---

## 🎯 What's Inside

```
├── policies/                    # APIM Policy Files
│   ├── basic-failover-policy.xml        # Basic failover (429/5xx handling)
│   ├── streaming-aware-failover-policy.xml  # SSE/streaming support
│   └── circuit-breaker-policy.xml       # Circuit breaker pattern
├── scripts/                     # Python Utilities
│   ├── load_test.py             # Multi-scenario load testing
│   ├── streaming_client.py      # Client-side retry for streaming
│   ├── requirements.txt         # Python dependencies
│   └── .env.example             # Environment template
└── diagrams/                    # Architecture Diagrams
    ├── Multi-RegionModelFailoverDesign.jpg  # High-level architecture
    ├── circuit-breaker.png      # Circuit breaker pattern
    ├── failover-flow.png        # Failover sequence diagram
    ├── load-test-scenarios.png  # Test scenarios visualization
    ├── request-lifecycle.png    # Request flow diagram
    └── streaming-flow.png       # SSE handling flow
```

---

## 🚀 Quick Start

### 1. Clone the Repository

```bash
git clone https://github.com/YOUR_USERNAME/azure-openai-multi-region-failover.git
cd azure-openai-multi-region-failover
```

### 2. Set Up Environment

```bash
cd scripts
cp .env.example .env
# Edit .env with your Azure OpenAI endpoints and keys
pip install -r requirements.txt
```

### 3. Deploy APIM Policy

1. Open your Azure API Management instance
2. Navigate to **APIs** → Your OpenAI API → **All operations**
3. Click **</>** (Code view) in the Inbound/Outbound processing
4. Copy the contents of the policy file that best fits your needs:
   - `policies/basic-failover-policy.xml` (Basic 429/5xx failover)
   - `policies/streaming-aware-failover-policy.xml` (For SSE/streaming support)
   - `policies/circuit-breaker-policy.xml` (Includes failure threshold protection)
5. Update the Named Values:
   - `{{primary-openai-key}}`
   - `{{secondary-openai-key}}`
   - Primary/Secondary endpoint URLs

### 4. Run Load Test

```bash
python load_test.py
```

---

## 📊 Architecture Overview

![Azure OpenAI Multi-Region Failover Architecture](diagrams/Multi-RegionModelFailoverDesign.jpg)

---

## 🔧 APIM Policy Features

### Basic Failover Policy
- Automatic retry on **HTTP 429** (Rate Limited)
- Automatic retry on **HTTP 5xx** (Server Errors)
- Response header injection (`X-Served-By`, `X-Failover`)
- Telemetry for monitoring and alerting

![Failover Flow](diagrams/failover-flow.png)

### Streaming-Aware Policy
- Detects `stream: true` in request body
- Disables response buffering for SSE passthrough
- Client-side retry guidance for streaming failures

![Streaming Flow](diagrams/streaming-flow.png)

### Circuit Breaker Policy
- Limits consecutive failover attempts
- Opens circuit after threshold (default: 10)
- Returns **503** with `Retry-After` header
- Auto-resets after cooldown period (default: 5 minutes)

![Circuit Breaker](diagrams/circuit-breaker.png)

---

## 📈 Load Test Results

| Scenario | Success Rate | Avg Latency | P95 Latency |
|----------|--------------|-------------|-------------|
| Direct Azure OpenAI | 87.3% | 1,521ms | 2,874ms |
| APIM Single Region | 88.1% | 1,698ms | 3,056ms |
| **APIM Multi-Region Failover** | **99.4%** | 2,184ms | 4,128ms |

> **Trade-off**: 44% higher latency for 12% improvement in success rate. Worth it for production reliability.

---

## 🌊 Streaming (SSE) Considerations

Azure OpenAI streaming responses use Server-Sent Events (SSE). APIM cannot failover mid-stream, so:

1. **Non-streaming requests**: Full APIM failover works
2. **Streaming requests**: Use client-side retry with `streaming_client.py`

```python
from streaming_client import stream_with_retry

async for chunk in stream_with_retry(
    messages=[{"role": "user", "content": "Hello!"}],
    max_retries=3
):
    print(chunk.choices[0].delta.content, end="")
```

---

## 🛠️ Configuration

### Required Named Values in APIM

| Named Value | Description |
|-------------|-------------|
| `primary-openai-key` | API key for primary region |
| `secondary-openai-key` | API key for secondary region |

### Environment Variables (for scripts)

```env
# Direct Azure OpenAI
DIRECT_OPENAI_ENDPOINT=https://your-resource.openai.azure.com
DIRECT_OPENAI_KEY=your-api-key

# APIM with Failover
APIM_FAILOVER_ENDPOINT=https://your-afd.azurefd.net
APIM_FAILOVER_KEY=your-subscription-key
```

---

## ⭐ Show Your Support

If this project helped you implement Azure OpenAI failover, please consider:

- ⭐ **Starring** this repository
- 🍴 **Forking** for your own use
- 📣 **Sharing** with your team

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

---

## 🙏 Acknowledgments

- Azure OpenAI team for the excellent service
- Microsoft documentation on APIM policies
- The cloud architecture community for feedback and improvements

---

**Built with ❤️ for the Azure community**
