# Hybrid Strategy - speichere als: api/apps/main_analyzer.py

import asyncio
import os

from apps.quick_analyzer_qdrant import QuickAnalyzerWithQdrant


class MainKnowledgeAnalyzer:
    """
    Main Analyzer with fallback strategy:
    1. Try quick TF-IDF analyzer (always works)
    2. Optionally upgrade to sentence-transformers if resources allow
    """

    def __init__(
        self,
        db_url: str = "postgresql://agent:secret@postgres:5432/agentic",
        use_premium: bool = False,
    ):

        self.db_url = db_url
        self.use_premium = use_premium

        # Always initialize the reliable analyzer
        self.quick_analyzer = QuickAnalyzerWithQdrant(db_url)
        self.premium_analyzer = None

        # Try to initialize premium analyzer if requested
        if use_premium:
            try:
                from apps.cpu_analyzer import CpuOptimizedAnalyzer

                self.premium_analyzer = CpuOptimizedAnalyzer(
                    db_url=db_url, qdrant_url="http://qdrant:6333"
                )
                print("🚀 Premium semantic analyzer loaded")
            except Exception as e:
                print(f"⚠️  Premium analyzer failed to load: {e}")
                print("📊 Falling back to TF-IDF analyzer")

    async def run_full_analysis(self, mode: str = "auto"):
        """
        Run analysis with fallback strategy

        Args:
            mode: "quick", "premium", or "auto"
        """
        print(f"🎯 Starting analysis in '{mode}' mode...")

        if mode == "quick" or not self.premium_analyzer:
            # Use reliable TF-IDF analyzer
            return await self._run_quick_analysis()

        elif mode == "premium" and self.premium_analyzer:
            # Try premium analyzer with fallback
            try:
                print("🚀 Attempting premium semantic analysis...")
                return await self._run_premium_analysis()
            except Exception as e:
                print(f"❌ Premium analysis failed: {e}")
                print("🔄 Falling back to quick analysis...")
                return await self._run_quick_analysis()

        else:  # mode == "auto"
            # Smart selection based on data size
            await self.quick_analyzer.load_data_from_db()

            message_count = len(self.quick_analyzer.messages_df)
            tag_count = (
                len(self.quick_analyzer.tags_df["tag"].unique())
                if len(self.quick_analyzer.tags_df) > 0
                else 0
            )

            print(f"📊 Data size: {message_count} messages, {tag_count} unique tags")

            # Use premium for larger datasets if available
            if (message_count > 50 or tag_count > 100) and self.premium_analyzer:
                try:
                    print("📈 Large dataset detected - trying premium analysis...")
                    return await self._run_premium_analysis()
                except:
                    print("🔄 Premium failed - using quick analysis...")
                    return await self._run_quick_analysis()
            else:
                print("📊 Using efficient TF-IDF analysis...")
                return await self._run_quick_analysis()

    async def _run_quick_analysis(self):
        """Run the reliable TF-IDF analysis"""
        print("⚡ Running Quick TF-IDF Analysis")
        return await self.quick_analyzer.run_analysis()

    async def _run_premium_analysis(self):
        """Run premium semantic analysis with error handling"""
        print("🧠 Running Premium Semantic Analysis")

        # Load data first (lightweight)
        await self.quick_analyzer.load_data_from_db()

        # Copy data to premium analyzer
        self.premium_analyzer.messages_df = self.quick_analyzer.messages_df
        self.premium_analyzer.tags_df = self.quick_analyzer.tags_df
        self.premium_analyzer.classifications_df = getattr(
            self.quick_analyzer, "classifications_df", None
        )

        # Run premium analysis
        return await self.premium_analyzer.run_full_analysis()

    async def semantic_search(self, query: str, limit: int = 10):
        """
        Smart search with fallback
        """
        if self.premium_analyzer:
            try:
                # Try semantic search
                return self.premium_analyzer.semantic_search(query, limit)
            except:
                print("🔄 Semantic search failed - using TF-IDF search...")

        # Fallback to TF-IDF search
        await self.quick_analyzer.load_data_from_db()
        return self.quick_analyzer.find_similar_messages(query, limit)

    def get_capabilities(self):
        """Return current analyzer capabilities"""
        capabilities = {
            "quick_analysis": True,
            "tag_clustering": True,
            "tfidf_search": True,
            "premium_analysis": self.premium_analyzer is not None,
            "semantic_search": self.premium_analyzer is not None,
            "vector_storage": self.premium_analyzer is not None,
        }

        print("🔧 Current capabilities:")
        for capability, available in capabilities.items():
            status = "✅" if available else "❌"
            print(f"  {status} {capability}")

        return capabilities


# Convenience functions for different use cases


async def run_quick_analysis():
    """Run quick reliable analysis"""
    analyzer = MainKnowledgeAnalyzer(use_premium=False)
    return await analyzer.run_analysis("quick")


async def run_premium_analysis():
    """Try premium analysis with fallback"""
    analyzer = MainKnowledgeAnalyzer(use_premium=True)
    return await analyzer.run_analysis("premium")


async def run_auto_analysis():
    """Smart analysis selection"""
    analyzer = MainKnowledgeAnalyzer(use_premium=True)
    return await analyzer.run_analysis("auto")


# FastAPI Integration
class AnalyticsEndpoints:
    """Ready-to-use endpoints for your FastAPI"""

    @staticmethod
    async def trigger_analysis(mode: str = "auto"):
        """Background analysis trigger"""
        try:
            analyzer = MainKnowledgeAnalyzer(use_premium=True)
            capabilities = analyzer.get_capabilities()

            if mode == "premium" and not capabilities["premium_analysis"]:
                return {
                    "status": "error",
                    "message": "Premium analysis not available",
                    "fallback": "Use 'quick' or 'auto' mode",
                }

            # Run analysis
            result = await analyzer.run_analysis(mode)

            return {
                "status": "success",
                "mode": mode,
                "capabilities": capabilities,
                "summary": result.get("summary", {}),
                "message": f"Analysis completed in {mode} mode",
            }

        except Exception as e:
            return {"status": "error", "message": f"Analysis failed: {str(e)}"}

    @staticmethod
    async def search(query: str, limit: int = 10):
        """Smart search endpoint"""
        try:
            analyzer = MainKnowledgeAnalyzer(use_premium=True)
            results = await analyzer.semantic_search(query, limit)

            return {
                "query": query,
                "results": results,
                "count": len(results),
                "method": "semantic" if analyzer.premium_analyzer else "tfidf",
            }

        except Exception as e:
            return {"error": f"Search failed: {str(e)}"}


# Usage examples:

# 1. Quick analysis (always works)
# result = asyncio.run(run_quick_analysis())

# 2. Try premium with fallback
# result = asyncio.run(run_premium_analysis())

# 3. Auto-select best method
# result = asyncio.run(run_auto_analysis())

# 4. Check what's available
# analyzer = MainKnowledgeAnalyzer(use_premium=True)
# capabilities = analyzer.get_capabilities()
