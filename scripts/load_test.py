#!/usr/bin/env python3
"""
Azure OpenAI Multi-Region Failover Load Test Script

This script tests three deployment scenarios:
1. Direct Azure OpenAI access
2. AFD + APIM with single region
3. AFD + APIM with multi-region failover

It measures success rates, latency, and failover behavior under load.
"""

import asyncio
import time
import random
import os
from dataclasses import dataclass, field
from typing import Optional
from collections import defaultdict

import httpx
from dotenv import load_dotenv

load_dotenv()

# ============================================================================
# CONFIGURATION - Update these values for your environment
# ============================================================================

@dataclass
class ScenarioConfig:
    """Configuration for a test scenario."""
    name: str
    endpoint: str
    api_key: str
    deployment: str
    api_version: str = "2024-08-01-preview"
    enabled: bool = True


# Configure your scenarios here
SCENARIOS = [
    ScenarioConfig(
        name="Direct Azure OpenAI",
        endpoint=os.getenv("DIRECT_OPENAI_ENDPOINT", ""),
        api_key=os.getenv("DIRECT_OPENAI_KEY", ""),
        deployment=os.getenv("DIRECT_OPENAI_DEPLOYMENT", "gpt-4o"),
        enabled=bool(os.getenv("DIRECT_OPENAI_ENDPOINT")),
    ),
    ScenarioConfig(
        name="AFD + APIM (Single Region)",
        endpoint=os.getenv("APIM_SINGLE_ENDPOINT", ""),
        api_key=os.getenv("APIM_SINGLE_KEY", ""),
        deployment=os.getenv("APIM_SINGLE_DEPLOYMENT", "gpt-4o"),
        enabled=bool(os.getenv("APIM_SINGLE_ENDPOINT")),
    ),
    ScenarioConfig(
        name="AFD + APIM (Multi-Region Failover)",
        endpoint=os.getenv("APIM_FAILOVER_ENDPOINT", ""),
        api_key=os.getenv("APIM_FAILOVER_KEY", ""),
        deployment=os.getenv("APIM_FAILOVER_DEPLOYMENT", "gpt-4o"),
        enabled=bool(os.getenv("APIM_FAILOVER_ENDPOINT")),
    ),
]

# Test parameters
TOTAL_REQUESTS = int(os.getenv("TOTAL_REQUESTS", "100"))
CONCURRENT_REQUESTS = int(os.getenv("CONCURRENT_REQUESTS", "20"))
SIMPLE_QUERY_RATIO = float(os.getenv("SIMPLE_QUERY_RATIO", "0.7"))

# ============================================================================
# QUERY DEFINITIONS
# ============================================================================

SIMPLE_QUERIES = [
    "What is 2+2?",
    "Name a primary color.",
    "What is the capital of France?",
    "Is water wet?",
    "How many days in a week?",
]

COMPLEX_QUERIES = [
    "Explain the theory of relativity in simple terms and provide three real-world applications.",
    "Write a detailed comparison of microservices vs monolithic architecture, including pros and cons.",
    "Describe the process of photosynthesis step by step, including the chemical equations involved.",
    "Explain how neural networks learn, including backpropagation and gradient descent concepts.",
]

# ============================================================================
# DATA STRUCTURES
# ============================================================================

@dataclass
class RequestResult:
    """Result of a single request."""
    success: bool
    latency_ms: float
    status_code: int
    query_type: str  # "simple" or "complex"
    served_by: Optional[str] = None
    failover: bool = False
    error: Optional[str] = None


@dataclass
class ScenarioResults:
    """Aggregated results for a scenario."""
    scenario_name: str
    results: list = field(default_factory=list)
    
    @property
    def total_requests(self) -> int:
        return len(self.results)
    
    @property
    def successful_requests(self) -> int:
        return sum(1 for r in self.results if r.success)
    
    @property
    def success_rate(self) -> float:
        if not self.results:
            return 0.0
        return (self.successful_requests / self.total_requests) * 100
    
    @property
    def avg_latency(self) -> float:
        successful = [r.latency_ms for r in self.results if r.success]
        return sum(successful) / len(successful) if successful else 0.0
    
    @property
    def p95_latency(self) -> float:
        successful = sorted([r.latency_ms for r in self.results if r.success])
        if not successful:
            return 0.0
        idx = int(len(successful) * 0.95)
        return successful[min(idx, len(successful) - 1)]
    
    @property
    def failover_count(self) -> int:
        return sum(1 for r in self.results if r.failover)

# ============================================================================
# REQUEST HANDLING
# ============================================================================

async def send_request(
    client: httpx.AsyncClient,
    config: ScenarioConfig,
    query: str,
    query_type: str,
) -> RequestResult:
    """Send a single request to Azure OpenAI."""
    
    url = f"{config.endpoint}/openai/deployments/{config.deployment}/chat/completions"
    params = {"api-version": config.api_version}
    headers = {
        "api-key": config.api_key,
        "Content-Type": "application/json",
    }
    payload = {
        "messages": [{"role": "user", "content": query}],
        "max_tokens": 100 if query_type == "simple" else 500,
        "temperature": 0.7,
    }
    
    start_time = time.perf_counter()
    
    try:
        response = await client.post(
            url,
            params=params,
            headers=headers,
            json=payload,
            timeout=60.0,
        )
        
        latency_ms = (time.perf_counter() - start_time) * 1000
        
        # Check for failover headers (set by APIM policy)
        served_by = response.headers.get("X-Served-By", "unknown")
        failover = response.headers.get("X-Failover", "false").lower() == "true"
        
        if response.status_code == 200:
            return RequestResult(
                success=True,
                latency_ms=latency_ms,
                status_code=response.status_code,
                query_type=query_type,
                served_by=served_by,
                failover=failover,
            )
        else:
            return RequestResult(
                success=False,
                latency_ms=latency_ms,
                status_code=response.status_code,
                query_type=query_type,
                served_by=served_by,
                failover=failover,
                error=f"HTTP {response.status_code}: {response.text[:200]}",
            )
            
    except httpx.TimeoutException:
        latency_ms = (time.perf_counter() - start_time) * 1000
        return RequestResult(
            success=False,
            latency_ms=latency_ms,
            status_code=0,
            query_type=query_type,
            error="Request timed out",
        )
    except Exception as e:
        latency_ms = (time.perf_counter() - start_time) * 1000
        return RequestResult(
            success=False,
            latency_ms=latency_ms,
            status_code=0,
            query_type=query_type,
            error=str(e),
        )


async def run_scenario(config: ScenarioConfig) -> ScenarioResults:
    """Run load test for a single scenario."""
    
    print(f"\n{'='*60}")
    print(f"Testing: {config.name}")
    print(f"{'='*60}")
    
    results = ScenarioResults(scenario_name=config.name)
    
    # Generate query mix
    queries = []
    for _ in range(TOTAL_REQUESTS):
        if random.random() < SIMPLE_QUERY_RATIO:
            queries.append((random.choice(SIMPLE_QUERIES), "simple"))
        else:
            queries.append((random.choice(COMPLEX_QUERIES), "complex"))
    
    # Process in batches
    async with httpx.AsyncClient() as client:
        semaphore = asyncio.Semaphore(CONCURRENT_REQUESTS)
        
        async def bounded_request(query: str, query_type: str) -> RequestResult:
            async with semaphore:
                return await send_request(client, config, query, query_type)
        
        tasks = [bounded_request(q, qt) for q, qt in queries]
        
        completed = 0
        for coro in asyncio.as_completed(tasks):
            result = await coro
            results.results.append(result)
            completed += 1
            
            # Progress indicator
            if completed % 10 == 0:
                print(f"  Progress: {completed}/{TOTAL_REQUESTS} requests completed")
    
    return results


# ============================================================================
# REPORTING
# ============================================================================

def print_report(all_results: list[ScenarioResults]):
    """Print a comprehensive comparison report."""
    
    print("\n")
    print("=" * 80)
    print("LOAD TEST RESULTS - MULTI-REGION FAILOVER COMPARISON")
    print("=" * 80)
    print(f"\nTest Parameters:")
    print(f"  - Total Requests: {TOTAL_REQUESTS}")
    print(f"  - Concurrent Requests: {CONCURRENT_REQUESTS}")
    print(f"  - Simple/Complex Ratio: {SIMPLE_QUERY_RATIO:.0%}/{1-SIMPLE_QUERY_RATIO:.0%}")
    
    print("\n" + "-" * 80)
    print("SUMMARY BY SCENARIO")
    print("-" * 80)
    
    for results in all_results:
        print(f"\n📊 {results.scenario_name}")
        print(f"   Success Rate: {results.success_rate:.1f}%")
        print(f"   Avg Latency:  {results.avg_latency:.0f}ms")
        print(f"   P95 Latency:  {results.p95_latency:.0f}ms")
        print(f"   Failovers:    {results.failover_count}")
        
        # Breakdown by query type
        simple_results = [r for r in results.results if r.query_type == "simple"]
        complex_results = [r for r in results.results if r.query_type == "complex"]
        
        if simple_results:
            simple_success = sum(1 for r in simple_results if r.success) / len(simple_results) * 100
            simple_avg = sum(r.latency_ms for r in simple_results if r.success) / max(1, sum(1 for r in simple_results if r.success))
            print(f"   Simple Queries:  {simple_success:.1f}% success, {simple_avg:.0f}ms avg")
        
        if complex_results:
            complex_success = sum(1 for r in complex_results if r.success) / len(complex_results) * 100
            complex_avg = sum(r.latency_ms for r in complex_results if r.success) / max(1, sum(1 for r in complex_results if r.success))
            print(f"   Complex Queries: {complex_success:.1f}% success, {complex_avg:.0f}ms avg")
    
    # Error summary
    print("\n" + "-" * 80)
    print("ERROR SUMMARY")
    print("-" * 80)
    
    for results in all_results:
        errors = defaultdict(int)
        for r in results.results:
            if not r.success and r.error:
                errors[r.error[:50]] += 1
        
        if errors:
            print(f"\n{results.scenario_name}:")
            for error, count in sorted(errors.items(), key=lambda x: -x[1]):
                print(f"   [{count}x] {error}")
        else:
            print(f"\n{results.scenario_name}: No errors")
    
    # Recommendations
    print("\n" + "-" * 80)
    print("RECOMMENDATIONS")
    print("-" * 80)
    
    if len(all_results) >= 2:
        best_success = max(all_results, key=lambda r: r.success_rate)
        best_latency = min(all_results, key=lambda r: r.avg_latency if r.avg_latency > 0 else float('inf'))
        
        print(f"\n✅ Best Success Rate: {best_success.scenario_name} ({best_success.success_rate:.1f}%)")
        print(f"⚡ Best Latency: {best_latency.scenario_name} ({best_latency.avg_latency:.0f}ms)")
        
        # Check if failover improves success rate significantly
        failover_results = next((r for r in all_results if "Failover" in r.scenario_name), None)
        if failover_results and failover_results.success_rate > 95:
            print(f"\n💡 Multi-region failover achieved {failover_results.success_rate:.1f}% success rate")
            if failover_results.failover_count > 0:
                print(f"   {failover_results.failover_count} requests were served by failover region")


# ============================================================================
# MAIN
# ============================================================================

async def main():
    """Main entry point."""
    
    print("🚀 Azure OpenAI Multi-Region Failover Load Test")
    print("=" * 60)
    
    enabled_scenarios = [s for s in SCENARIOS if s.enabled]
    
    if not enabled_scenarios:
        print("\n⚠️  No scenarios configured!")
        print("Please set environment variables or update the SCENARIOS configuration.")
        print("\nRequired environment variables:")
        print("  - DIRECT_OPENAI_ENDPOINT, DIRECT_OPENAI_KEY")
        print("  - APIM_SINGLE_ENDPOINT, APIM_SINGLE_KEY")
        print("  - APIM_FAILOVER_ENDPOINT, APIM_FAILOVER_KEY")
        return
    
    print(f"\nEnabled scenarios: {len(enabled_scenarios)}")
    for s in enabled_scenarios:
        print(f"  - {s.name}")
    
    all_results = []
    for scenario in enabled_scenarios:
        results = await run_scenario(scenario)
        all_results.append(results)
    
    print_report(all_results)


if __name__ == "__main__":
    asyncio.run(main())
