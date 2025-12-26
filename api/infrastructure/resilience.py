"""
Resilience patterns for external API calls:
- Retry logic with exponential backoff
- Circuit breaker pattern
- Network health monitoring
"""
import asyncio
import time
from datetime import datetime, timedelta
from enum import Enum
from functools import wraps
from typing import Callable, Optional, Any
import logging

logger = logging.getLogger(__name__)


class CircuitState(Enum):
    """Circuit breaker states"""
    CLOSED = "closed"      # Normal operation
    OPEN = "open"          # Failing, reject requests
    HALF_OPEN = "half_open"  # Testing if service recovered


class CircuitBreaker:
    """
    Circuit breaker pattern implementation for external API calls.

    Prevents cascading failures by:
    - Opening circuit after failure threshold
    - Rejecting requests while circuit is open
    - Automatically attempting recovery
    """

    def __init__(
        self,
        name: str,
        failure_threshold: int = 10,
        recovery_timeout: int = 60,
        success_threshold: int = 3
    ):
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.success_threshold = success_threshold

        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.success_count = 0
        self.last_failure_time: Optional[datetime] = None
        self.opened_at: Optional[datetime] = None

    def call(self, func: Callable, *args, **kwargs) -> Any:
        """Execute function with circuit breaker protection"""
        if self.state == CircuitState.OPEN:
            if self._should_attempt_reset():
                logger.info(f"🔄 [{self.name}] Circuit entering HALF_OPEN state (testing recovery)")
                self.state = CircuitState.HALF_OPEN
            else:
                time_since_open = (datetime.now() - self.opened_at).seconds if self.opened_at else 0
                wait_time = self.recovery_timeout - time_since_open
                raise CircuitBreakerOpenError(
                    f"Circuit breaker [{self.name}] is OPEN. "
                    f"Retry in {wait_time}s. "
                    f"({self.failure_count} consecutive failures)"
                )

        try:
            result = func(*args, **kwargs)
            self._on_success()
            return result
        except Exception as e:
            self._on_failure()
            raise

    async def call_async(self, func: Callable, *args, **kwargs) -> Any:
        """Execute async function with circuit breaker protection"""
        if self.state == CircuitState.OPEN:
            if self._should_attempt_reset():
                logger.info(f"🔄 [{self.name}] Circuit entering HALF_OPEN state (testing recovery)")
                self.state = CircuitState.HALF_OPEN
            else:
                time_since_open = (datetime.now() - self.opened_at).seconds if self.opened_at else 0
                wait_time = self.recovery_timeout - time_since_open
                raise CircuitBreakerOpenError(
                    f"Circuit breaker [{self.name}] is OPEN. "
                    f"Retry in {wait_time}s. "
                    f"({self.failure_count} consecutive failures)"
                )

        try:
            result = await func(*args, **kwargs)
            self._on_success()
            return result
        except Exception as e:
            self._on_failure()
            raise

    def _on_success(self):
        """Handle successful call"""
        if self.state == CircuitState.HALF_OPEN:
            self.success_count += 1
            logger.info(
                f"✅ [{self.name}] Success in HALF_OPEN state "
                f"({self.success_count}/{self.success_threshold})"
            )

            if self.success_count >= self.success_threshold:
                logger.info(f"🟢 [{self.name}] Circuit CLOSED (service recovered)")
                self._reset()
        else:
            # Reset failure count on successful call in CLOSED state
            if self.failure_count > 0:
                logger.info(f"✅ [{self.name}] Service recovered, resetting failure count")
                self.failure_count = 0

    def _on_failure(self):
        """Handle failed call"""
        self.failure_count += 1
        self.last_failure_time = datetime.now()

        if self.state == CircuitState.HALF_OPEN:
            logger.warning(f"❌ [{self.name}] Failed in HALF_OPEN state, reopening circuit")
            self._open()
        elif self.failure_count >= self.failure_threshold:
            logger.error(
                f"🔴 [{self.name}] Circuit OPEN "
                f"({self.failure_count} consecutive failures, threshold: {self.failure_threshold})"
            )
            self._open()
        else:
            logger.warning(
                f"⚠️  [{self.name}] Failure {self.failure_count}/{self.failure_threshold}"
            )

    def _open(self):
        """Open the circuit"""
        self.state = CircuitState.OPEN
        self.opened_at = datetime.now()
        self.success_count = 0

    def _reset(self):
        """Reset circuit to closed state"""
        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.success_count = 0
        self.opened_at = None

    def _should_attempt_reset(self) -> bool:
        """Check if enough time has passed to attempt reset"""
        if not self.opened_at:
            return True

        time_open = datetime.now() - self.opened_at
        return time_open.total_seconds() >= self.recovery_timeout

    def get_status(self) -> dict:
        """Get current circuit breaker status"""
        return {
            "name": self.name,
            "state": self.state.value,
            "failure_count": self.failure_count,
            "failure_threshold": self.failure_threshold,
            "success_count": self.success_count,
            "opened_at": self.opened_at.isoformat() if self.opened_at else None,
            "last_failure_time": self.last_failure_time.isoformat() if self.last_failure_time else None
        }


class CircuitBreakerOpenError(Exception):
    """Raised when circuit breaker is open"""
    pass


def retry_with_backoff(
    max_retries: int = 3,
    initial_delay: float = 1.0,
    max_delay: float = 10.0,
    exponential_base: float = 2.0,
    exceptions: tuple = (Exception,)
):
    """
    Decorator for async functions to add retry logic with exponential backoff.

    Args:
        max_retries: Maximum number of retry attempts
        initial_delay: Initial delay in seconds
        max_delay: Maximum delay in seconds
        exponential_base: Base for exponential backoff calculation
        exceptions: Tuple of exceptions to catch and retry

    Example:
        @retry_with_backoff(max_retries=3, initial_delay=1.0)
        async def call_external_api():
            ...
    """
    def decorator(func: Callable):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            last_exception = None

            for attempt in range(max_retries + 1):
                try:
                    return await func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e

                    # Don't retry on last attempt
                    if attempt == max_retries:
                        logger.error(
                            f"❌ [{func.__name__}] Failed after {max_retries} retries: {e}"
                        )
                        raise

                    # Calculate delay with exponential backoff
                    delay = min(
                        initial_delay * (exponential_base ** attempt),
                        max_delay
                    )

                    logger.warning(
                        f"⚠️  [{func.__name__}] Attempt {attempt + 1}/{max_retries} failed: {e}. "
                        f"Retrying in {delay:.1f}s..."
                    )

                    await asyncio.sleep(delay)

            # Should never reach here, but just in case
            raise last_exception

        return wrapper
    return decorator


# Global circuit breakers for different services
_circuit_breakers = {}


def get_circuit_breaker(
    name: str,
    failure_threshold: int = 10,
    recovery_timeout: int = 60,
    success_threshold: int = 3
) -> CircuitBreaker:
    """
    Get or create a circuit breaker instance.

    Args:
        name: Unique name for the circuit breaker
        failure_threshold: Number of failures before opening circuit
        recovery_timeout: Seconds to wait before attempting recovery
        success_threshold: Number of successes needed to close circuit

    Returns:
        CircuitBreaker instance
    """
    if name not in _circuit_breakers:
        _circuit_breakers[name] = CircuitBreaker(
            name=name,
            failure_threshold=failure_threshold,
            recovery_timeout=recovery_timeout,
            success_threshold=success_threshold
        )

    return _circuit_breakers[name]


def get_all_circuit_breaker_status() -> dict:
    """Get status of all circuit breakers"""
    return {
        name: breaker.get_status()
        for name, breaker in _circuit_breakers.items()
    }
