import pytest
from bot.execution_engine.state_machine import OrderStatus, next_state


def test_detected_to_pending_approval():
    result = next_state(OrderStatus.DETECTED, "approve")
    assert result == OrderStatus.PENDING_APPROVAL


def test_detected_to_skipped():
    result = next_state(OrderStatus.DETECTED, "reject")
    assert result == OrderStatus.SKIPPED


def test_approved_to_leg1_placed():
    result = next_state(OrderStatus.APPROVED, "place_leg1")
    assert result == OrderStatus.LEG1_PLACED


def test_leg1_filled_to_leg2_placed():
    result = next_state(OrderStatus.LEG1_FILLED, "place_leg2")
    assert result == OrderStatus.LEG2_PLACED


def test_leg1_timeout():
    result = next_state(OrderStatus.LEG1_PLACED, "timeout")
    assert result == OrderStatus.LEG1_CANCELLED


def test_invalid_transition():
    result = next_state("nonexistent", "approve")
    assert result is None
