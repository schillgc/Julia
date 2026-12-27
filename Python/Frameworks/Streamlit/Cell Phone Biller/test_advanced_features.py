"""Advanced feature tests for T-Mobile Family Bill Calculator."""
import json
import io
import pytest
from pathlib import Path
from app import TMobileBillCalculator, format_currency, export_to_pdf, track_historical_bill, get_bill_statistics, HISTORICAL_DATA, get_all_statistics


class TestPDFExport:
    """Test PDF export functionality."""

    def test_pdf_export_basic(self):
        """Test basic PDF export generates valid PDF."""
        calc = TMobileBillCalculator()
        calc.expected_total_bill = 90.0
        bills = calc.calculate_all_bills()
        pdf_data = export_to_pdf(bills, calc)
        assert pdf_data.startswith(b"%PDF-")
        assert len(pdf_data) > 100  # Substantial PDF content

    def test_pdf_export_with_dynamic_groups(self):
        """Test PDF export with dynamic plan groups."""
        calc = TMobileBillCalculator()
        calc.family_members = ['Line A', 'Line B', 'Line C']
        calc.phone_numbers = {'Line A': '555-1111', 'Line B': '555-2222', 'Line C': '555-3333'}
        calc.plan_groups['group_one'] = {'members': ['Line A'], 'total_cost': 50.0, 'cost_per_member': 50.0}
        calc.plan_groups['group_two'] = {'members': ['Line B'], 'total_cost': 40.0, 'cost_per_member': 40.0}
        calc.plan_groups['group_three'] = {'members': ['Line C'], 'total_cost': 30.0, 'cost_per_member': 30.0}
        calc.expected_total_bill = 120.0  # 50 + 40 + 30 = 120
        bills = calc.calculate_all_bills()
        pdf_data = export_to_pdf(bills, calc)
        assert pdf_data.startswith(b"%PDF-")


class TestHistoricalTracking:
    """Test historical bill tracking functionality."""

    def test_track_historical_bill_basic(self):
        """Test basic historical tracking works."""
        # Reset historical data
        HISTORICAL_DATA.clear()
        
        # Track several bills
        track_historical_bill('Line A', 50.0)
        track_historical_bill('Line A', 55.0)
        track_historical_bill('Line A', 60.0)
        
        # Verify data is stored
        assert 'Line A' in HISTORICAL_DATA
        assert len(HISTORICAL_DATA['Line A']) == 3
        assert HISTORICAL_DATA['Line A'] == [50.0, 55.0, 60.0]

    def test_get_bill_statistics(self):
        """Test bill statistics calculation."""
        HISTORICAL_DATA.clear()
        
        # Track bills for Line A
        track_historical_bill('Line A', 50.0)
        track_historical_bill('Line A', 60.0)
        track_historical_bill('Line A', 70.0)
        
        stats = get_bill_statistics('Line A')
        assert stats['count'] == 3
        assert stats['min'] == 50.0
        assert stats['max'] == 70.0
        assert stats['avg'] == 60.0
        assert 'trend' in stats

    def test_get_bill_statistics_trend(self):
        """Test trend detection in statistics."""
        HISTORICAL_DATA.clear()
        
        # Increasing bills
        for amount in [50, 60, 70, 80, 90]:
            track_historical_bill('Line A', amount)
        
        stats = get_bill_statistics('Line A')
        assert stats['trend'] == 'increasing'
        
        # Decreasing bills
        HISTORICAL_DATA.clear()
        for amount in [90, 80, 70, 60, 50]:
            track_historical_bill('Line A', amount)
        
        stats = get_bill_statistics('Line A')
        assert stats['trend'] == 'decreasing'

    def test_get_all_statistics(self):
        """Test getting statistics for all members."""
        HISTORICAL_DATA.clear()
        
        # Track bills for Line A only
        track_historical_bill('Line A', 50.0)
        track_historical_bill('Line A', 60.0)
        
        stats = get_all_statistics(['Line A'])
        assert 'Line A' in stats
        assert stats['Line A']['count'] == 2


class TestDiscountCalculations:
    """Test discount calculation edge cases."""

    def test_multi_line_discount(self):
        """Test multi-line discount calculations."""
        calc = TMobileBillCalculator()
        calc.discounts_config['multi_line_discount'] = 10.0
        calc.discounts_config['multi_line_discount_members'] = ['Line A', 'Line B']
        
        calc.expected_total_bill = 70.0  # 50+40 = 90, minus 20 = 70
        bills = calc.calculate_all_bills()
        
        # Both lines get $10 discount
        assert bills['Line A']['total'] < 50.0  # Original base was 50
        assert bills['Line B']['total'] < 40.0  # Original base was 40

    def test_per_line_auto_pay(self):
        """Test per-line auto pay discount."""
        calc = TMobileBillCalculator()
        calc.discounts_config['auto_pay_per_line'] = 5.0
        
        calc.expected_total_bill = 80.0  # 50+40 = 90, minus 10 = 80
        bills = calc.calculate_all_bills()
        
        # Each line should have $5 auto pay
        for member in calc.family_members:
            discount = calc.calculate_discounts(member)
            assert discount >= 5.0


class TestPlanGroupManagement:
    """Test dynamic plan group management."""

    def test_add_remove_plan_groups(self):
        """Test adding and removing plan groups."""
        calc = TMobileBillCalculator()
        
        # Start with default 2 groups
        assert len(calc.plan_groups) >= 2
        
        # Add a third group
        calc.plan_groups['group_three'] = {'members': [], 'total_cost': 0.0, 'cost_per_member': 0.0}
        assert len(calc.plan_groups) == 3
        
        # Remove the third group
        del calc.plan_groups['group_three']
        assert len(calc.plan_groups) == 2

    def test_plan_group_cost_per_member(self):
        """Test that cost per member is calculated correctly."""
        calc = TMobileBillCalculator()
        calc.plan_groups['group_one']['total_cost'] = 100.0
        calc.plan_groups['group_one']['members'] = ['Line A', 'Line B']
        
        # Cost per member should be 50.0 (100 / 2)
        assert calc.plan_groups['group_one']['cost_per_member'] == 50.0


class TestConfigurationImportExport:
    """Test configuration import/export functionality."""

    def test_config_import_export_roundtrip(self):
        """Test config can be imported and exported."""
        calc = TMobileBillCalculator()
        
        # Modify config
        calc.discounts_config['multi_line_discount'] = 15.0
        calc.plan_groups['group_three'] = {'members': ['Line A'], 'total_cost': 50.0, 'cost_per_member': 50.0}
        
        # Save config
        calc.save_configuration()
        
        # Create new calculator from saved config
        calc2 = TMobileBillCalculator(config_file=calc.config_file)
        
        # Verify config transferred
        assert calc2.discounts_config['multi_line_discount'] == 15.0
        assert 'group_three' in calc2.plan_groups


class TestBasePlanCostCalculations:
    """Test base plan cost calculations."""

    def test_base_plan_cost_single_group(self):
        """Test base plan cost for single group member."""
        calc = TMobileBillCalculator()
        cost = calc._calculate_base_plan_cost('Line A')
        assert cost == 50.0

    def test_base_plan_cost_multi_group(self):
        """Test base plan cost across multiple groups."""
        calc = TMobileBillCalculator()
        calc.family_members = ['Line A', 'Line B']
        calc.plan_groups['group_one'] = {'members': ['Line A'], 'total_cost': 50.0, 'cost_per_member': 50.0}
        calc.plan_groups['group_two'] = {'members': ['Line B'], 'total_cost': 40.0, 'cost_per_member': 40.0}
        
        assert calc._calculate_base_plan_cost('Line A') == 50.0
        assert calc._calculate_base_plan_cost('Line B') == 40.0

    def test_base_plan_cost_unknown_member(self):
        """Test base plan cost for unknown member raises error."""
        calc = TMobileBillCalculator()
        with pytest.raises(ValueError):
            calc._calculate_base_plan_cost('Unknown Member')