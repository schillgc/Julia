# app.py
import json
import os
import io
import functools
import logging
from datetime import date, datetime
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from typing import Dict, List, Optional, Tuple, Any, Callable, Union

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from pathlib import Path

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Historical tracking data store (in-memory for this session)
# In production, this would connect to a database
HISTORICAL_DATA: Dict[str, List[float]] = {}

# Configure the page
st.set_page_config(
    page_title="T-Mobile Family Bill Calculator",
    page_icon="📱",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Local configuration is intentionally excluded from source control.
CONFIG_FILE = os.environ.get("TMOBILE_CONFIG_FILE", "tmobile_config.json")
ALLOWED_TOTAL_DEVIATION = 0.01  # Allow 1 cent deviation due to floating point math

# Type aliases for configuration structure
ConfigDict = Dict[str, Any]
FamilyMemberConfig = Dict[str, Union[str, float, List[str]]]
PlanGroupConfig = Dict[str, Union[str, float, List[str]]]
DiscountConfig = Dict[str, Union[str, Any, List[str]]]
EquipmentConfig = Dict[str, Union[str, float]]
ProtectionPlanConfig = Dict[str, Union[str, float]]
PlanFeatureConfig = Dict[str, Union[str, float]]
PlanGroupsConfig = Dict[str, PlanGroupConfig]
DiscountTypes = Dict[str, float]

class ConfigurationError(Exception):
    """Custom exception for configuration errors"""
    pass


class ValidationError(Exception):
    """Custom exception for validation errors"""
    pass


class TMobileBillCalculator:
    """Calculator for T-Mobile family bill distribution with validation and persistence"""

    def __init__(self, config_file: str = CONFIG_FILE) -> None:
        self.config_file: str = config_file
        self.load_configuration()
        self.validate_initial_config()

    # Configuration attribute types
    family_members: List[str]
    phone_numbers: Dict[str, str]
    plan_groups: PlanGroupsConfig
    discounts_config: DiscountConfig
    equipment_config: EquipmentConfig
    protection_plans: Dict[str, ProtectionPlanConfig]
    plan_features: Dict[str, PlanFeatureConfig]
    one_time_charges: Dict[str, float]
    expected_total_bill: Optional[float]

    def load_configuration(self) -> None:
        """Load configuration from JSON file or create default"""
        try:
            config_path = Path(self.config_file)
            if config_path.exists():
                with open(self.config_file, 'r') as f:
                    config: ConfigDict = json.load(f)
                logger.info("Configuration loaded from file")
            else:
                config = self.get_default_config()
                self.save_configuration(config)
                logger.info("Default configuration created and saved")

            self._apply_configuration(config)

        except Exception as e:
            logger.error(f"Error loading configuration: {e}")
            st.error(f"Configuration error: {e}")
            # Fall back to default config
            config = self.get_default_config()
            self._apply_configuration(config)

    def get_default_config(self) -> ConfigDict:
        """Return a synthetic, non-personal starter configuration."""
        return {
            "family_members": ["Line A", "Line B"],
            "phone_numbers": {"Line A": "Not configured", "Line B": "Not configured"},
            "plan_groups": {
                "group_one": {"members": ["Line A"], "total_cost": 50.0, "cost_per_member": 50.0},
                "group_two": {"members": ["Line B"], "total_cost": 40.0, "cost_per_member": 40.0}
            },
            "discounts_config": {
                "auto_pay": 0.0,
                "legacy_tmobile_perk": 0.0,
                "legacy_tmobile_perk_members": [],
                "line_on_us": 0.0,
                "line_on_us_members": [],
                "multi_line_discount": 0.0,
                "multi_line_discount_members": [],
                "auto_pay_per_line": 0.0
            },
            "equipment_config": {
                "iphone_16_installment": 0.0,
                "accessories_installment": 0.0,
                "iphone_16_assigned_to": "Line A",
                "accessories_assigned_to": "Line A"
            },
            "protection_plans": {
                "protection_360_tier5": 0.0,
                "protected_members": []
            },
            "plan_features": {
                "unlimited_plus": {"cost": 0.0, "assigned_to": "Line A"}
            },
            "one_time_charges": {},
            "expected_total_bill": None
        }

    def _apply_configuration(self, config: ConfigDict) -> None:
        """Apply configuration to instance variables with validation"""
        try:
            self.family_members = config["family_members"]
            self.phone_numbers = config["phone_numbers"]
            self.plan_groups = config["plan_groups"]
            self.discounts_config = config["discounts_config"]
            self.equipment_config = config["equipment_config"]
            self.protection_plans = config["protection_plans"]
            self.plan_features = config["plan_features"]
            self.one_time_charges = config.get("one_time_charges", {})
            configured_total = config.get("expected_total_bill")
            self.expected_total_bill: Optional[float] = (
                None if configured_total in (None, "") else float(configured_total)
            )
            if self.expected_total_bill is not None and self.expected_total_bill < 0:
                raise ConfigurationError("expected_total_bill must be zero or greater")

            # Derive per-member plan costs from the supplied local configuration.
            for group_name, group in self.plan_groups.items():
                members: List[str] = group["members"]
                if not members:
                    raise ConfigurationError(f"{group_name} must contain at least one member")
                group["cost_per_member"] = float(group["total_cost"]) / len(members)

        except KeyError as e:
            raise ConfigurationError(f"Missing required configuration key: {e}")

    def save_configuration(self, config: Optional[ConfigDict] = None) -> None:
        """Save current configuration to file"""
        try:
            if config is None:
                config: ConfigDict = {
                    "family_members": self.family_members,
                    "phone_numbers": self.phone_numbers,
                    "plan_groups": self.plan_groups,
                    "discounts_config": self.discounts_config,
                    "equipment_config": self.equipment_config,
                    "protection_plans": self.protection_plans,
                    "plan_features": self.plan_features,
                    "one_time_charges": self.one_time_charges,
                    "expected_total_bill": self.expected_total_bill
                }

            with open(self.config_file, 'w') as f:
                json.dump(config, f, indent=2)
            logger.info("Configuration saved successfully")

        except Exception as e:
            logger.error(f"Error saving configuration: {e}")
            raise ConfigurationError(f"Failed to save configuration: {e}")

    def validate_initial_config(self) -> None:
        """Validate initial configuration"""
        errors: List[str] = []

        # Check all family members have phone numbers
        for member in self.family_members:
            if member not in self.phone_numbers:
                errors.append(f"Missing phone number for {member}")

        # Check plan group members exist
        for group_name, group in self.plan_groups.items():
            for member in group["members"]:
                if member not in self.family_members:
                    errors.append(f"Member {member} in {group_name} not in family members")

        if errors:
            raise ValidationError("Configuration errors: " + "; ".join(errors))

    @functools.lru_cache(maxsize=1)
    def calculate_all_bills(self) -> Dict[str, Dict[str, float]]:
        """Calculate T-Mobile bills for all family members with caching"""
        all_bills: Dict[str, Dict[str, float]] = {}
        for member in self.family_members:
            all_bills[member] = self.calculate_member_bill(member)

        self.validate_totals(all_bills)
        return all_bills

    def calculate_member_bill(self, family_member: str) -> Dict[str, float]:
        """Calculate complete T-Mobile bill for a family member"""
        if family_member not in self.family_members:
            raise ValueError(f"Unknown family member: {family_member}")

        try:
            base_plan: float = self._calculate_base_plan_cost(family_member)
            discounts: float = self.calculate_discounts(family_member)
            equipment: float = self._calculate_equipment_charges(family_member)
            protection: float = self._calculate_protection_plans(family_member)
            plan_features: float = self._calculate_plan_features(family_member)
            one_time_charges: float = self._calculate_one_time_charges(family_member)

            # Calculate final charges - FIXED: Apply discounts to base plan
            final_base_plan: float = max(0, base_plan - discounts)
            plans_and_services: float = final_base_plan + plan_features
            total_charges: float = (plans_and_services + equipment + protection + one_time_charges)

            # Ensure no negative totals
            if total_charges < 0:
                logger.warning(f"Negative total for {family_member}: {total_charges}")
                total_charges = 0.0

            return {
                "base_plan": final_base_plan,  # This is after discounts
                "discounts": discounts,
                "plan_features": plan_features,
                "plans_and_services": plans_and_services,
                "equipment": equipment,
                "protection": protection,
                "one_time_charges": one_time_charges,
                "total": total_charges
            }

        except Exception as e:
            logger.error(f"Error calculating bill for {family_member}: {e}")
            raise

    def _calculate_base_plan_cost(self, family_member: str) -> float:
        """Calculate base plan cost for a family member BEFORE discounts"""
        for group_name, group in self.plan_groups.items():
            if family_member in group["members"]:
                return group["cost_per_member"]
        raise ValueError(f"Family member {family_member} not in any plan group")

    def calculate_discounts(self, family_member: str) -> float:
        """Calculate applicable T-Mobile discounts for a family member"""
        total_discount: float = 0.0

        # T-Mobile AutoPay discount for everyone
        total_discount += float(self.discounts_config.get("auto_pay", 0.0))

        # Per-line AutoPay discount (additional auto pay per line)
        total_discount += float(self.discounts_config.get("auto_pay_per_line", 0.0))

        # Optional member assignments come from the local configuration.
        legacy_perk_members: List[str] = self.discounts_config.get("legacy_tmobile_perk_members", [])
        if family_member in legacy_perk_members:
            total_discount += float(self.discounts_config.get("legacy_tmobile_perk", 0.0))

        line_on_us_members: List[str] = self.discounts_config.get("line_on_us_members", [])
        if family_member in line_on_us_members:
            total_discount += float(self.discounts_config.get("line_on_us", 0.0))

        # Multi-line discount applied if member is in multi_line_discount_members
        multi_line_members: List[str] = self.discounts_config.get("multi_line_discount_members", [])
        if family_member in multi_line_members:
            total_discount += float(self.discounts_config.get("multi_line_discount", 0.0))

        return total_discount

    def _calculate_equipment_charges(self, family_member: str) -> float:
        """Calculate T-Mobile equipment charges for a family member"""
        equipment_charge: float = 0.0

        # iPhone 16 installment
        if family_member == self.equipment_config["iphone_16_assigned_to"]:
            equipment_charge += float(self.equipment_config["iphone_16_installment"])

        # Accessories installment
        if family_member == self.equipment_config["accessories_assigned_to"]:
            equipment_charge += float(self.equipment_config["accessories_installment"])

        return equipment_charge

    def _calculate_protection_plans(self, family_member: str) -> float:
        """Calculate T-Mobile protection plan charges for a family member"""
        protected_members: List[str] = self.protection_plans["protected_members"]
        if family_member in protected_members:
            return float(self.protection_plans["protection_360_tier5"])
        return 0.0

    def _calculate_plan_features(self, family_member: str) -> float:
        """Calculate T-Mobile plan features (not protection)"""
        if family_member == self.plan_features["unlimited_plus"]["assigned_to"]:
            return float(self.plan_features["unlimited_plus"]["cost"])
        return 0.0

    def _calculate_one_time_charges(self, family_member: str) -> float:
        """Calculate one-time charges for a family member"""
        return float(self.one_time_charges.get(family_member, 0.0))

    def validate_totals(self, all_bills: Dict[str, Dict[str, float]]) -> None:
        """Validate that all components sum to expected totals"""
        try:
            if self.expected_total_bill is None:
                logger.info("Total reconciliation skipped: configure expected_total_bill in the private local config to enable it.")
                return

            # Calculate expected components from bill
            total_base_plan: float = sum(bill['base_plan'] for bill in all_bills.values())
            total_equipment: float = sum(bill['equipment'] for bill in all_bills.values())
            total_protection: float = sum(bill['protection'] for bill in all_bills.values())
            total_plan_features: float = sum(bill['plan_features'] for bill in all_bills.values())
            total_one_time: float = sum(bill['one_time_charges'] for bill in all_bills.values())

            calculated_total: float = total_base_plan + total_equipment + total_protection + total_plan_features + total_one_time

            if abs(calculated_total - self.expected_total_bill) > ALLOWED_TOTAL_DEVIATION:
                error_msg: str = (
                    f"Total bill validation failed:\n"
                    f"  Calculated: ${calculated_total:.2f}\n"
                    f"  Expected: ${self.expected_total_bill:.2f}\n"
                    f"  Difference: ${calculated_total - self.expected_total_bill:.2f}\n\n"
                    f"Breakdown:\n"
                    f"  Base Plans: ${total_base_plan:.2f}\n"
                    f"  Equipment: ${total_equipment:.2f}\n"
                    f"  Protection: ${total_protection:.2f}\n"
                    f"  Plan Features: ${total_plan_features:.2f}\n"
                    f"  One-time Charges: ${total_one_time:.2f}"
                )
                logger.error(error_msg)
                raise ValidationError(error_msg)

            logger.info(f"Total validation passed: ${calculated_total:.2f}")

        except Exception as e:
            logger.error(f"Validation error: {e}")
            raise

    def export_to_csv(self, all_bills: Dict[str, Dict[str, float]]) -> str:
        """Export bill data to CSV format"""
        try:
            data: List[Dict[str, Union[str, float]]] = []
            for member, bill in all_bills.items():
                row: Dict[str, Union[str, float]] = {
                    'Member': member,
                    'Phone Number': self.phone_numbers.get(member, ''),
                    'Base Plan': bill['base_plan'],
                    'Discounts': bill['discounts'],
                    'Plan Features': bill['plan_features'],
                    'Equipment': bill['equipment'],
                    'Protection': bill['protection'],
                    'One-time Charges': bill['one_time_charges'],
                    'Total': bill['total']
                }
                data.append(row)

            df = pd.DataFrame(data)
            csv_data: str = df.to_csv(index=False)
            return csv_data

        except Exception as e:
            logger.error(f"Error exporting to CSV: {e}")
            raise

    def export_to_excel(self, all_bills: Dict[str, Dict[str, float]]) -> bytes:
        """Export bill data to Excel format"""
        try:
            data: List[Dict[str, Union[str, float]]] = []
            for member, bill in all_bills.items():
                row: Dict[str, Union[str, float]] = {
                    'Member': member,
                    'Phone Number': self.phone_numbers.get(member, ''),
                    'Base Plan': bill['base_plan'],
                    'Discounts': bill['discounts'],
                    'Plan Features': bill['plan_features'],
                    'Equipment': bill['equipment'],
                    'Protection': bill['protection'],
                    'One-time Charges': bill['one_time_charges'],
                    'Total': bill['total']
                }
                data.append(row)

            df = pd.DataFrame(data)

            # Keep potentially sensitive exports in memory rather than writing them to disk.
            output_buffer = io.BytesIO()
            output = pd.ExcelWriter(output_buffer, engine='xlsxwriter')
            df.to_excel(output, index=False, sheet_name='T-Mobile Bills')

            # Auto-adjust column widths
            worksheet = output.sheets['T-Mobile Bills']
            for i, col in enumerate(df.columns):
                max_len: int = max(df[col].astype(str).str.len().max(), len(col)) + 2
                worksheet.set_column(i, i, max_len)

            output.close()

            excel_data: bytes = output_buffer.getvalue()
            return excel_data

        except Exception as e:
            logger.error(f"Error exporting to Excel: {e}")
            raise


def format_currency(amount: float) -> str:
    """Format USD consistently without depending on the host's installed locales."""
    return f"${amount:,.2f}"


def track_historical_bill(member: str, amount: float) -> None:
    """Track a bill amount for a member for historical analysis."""
    if member not in HISTORICAL_DATA:
        HISTORICAL_DATA[member] = []
    HISTORICAL_DATA[member].append(amount)
    # Keep only last 12 entries
    if len(HISTORICAL_DATA[member]) > 12:
        HISTORICAL_DATA[member] = HISTORICAL_DATA[member][-12:]


def get_bill_statistics(member: str) -> Dict[str, Optional[float]]:
    """Get statistical analysis of historical bills for a member."""
    if member not in HISTORICAL_DATA or not HISTORICAL_DATA[member]:
        return {"count": 0, "min": None, "max": None, "avg": None, "trend": "stable"}
    
    data = HISTORICAL_DATA[member]
    
    if len(data) < 2:
        return {"count": len(data), "min": data[0], "max": data[0], "avg": data[0], "trend": "stable"}
    
    avg = sum(data) / len(data)
    min_val = min(data)
    max_val = max(data)
    
    # Calculate trend (compare first half to second half)
    mid = len(data) // 2
    first_half_avg = sum(data[:mid]) / max(mid, 1)
    second_half_avg = sum(data[mid:]) / max(len(data) - mid, 1)
    
    if second_half_avg > first_half_avg * 1.01:
        trend = "increasing"
    elif second_half_avg < first_half_avg * 0.99:
        trend = "decreasing"
    else:
        trend = "stable"
    
    return {"count": len(data), "min": min_val, "max": max_val, "avg": avg, "trend": trend}


def get_historical_data(member: str) -> List[float]:
    """Get raw historical data for a member."""
    return HISTORICAL_DATA.get(member, [])


def get_all_statistics(members: List[str]) -> Dict[str, Dict[str, Optional[float]]]:
    """Get statistics for all specified members."""
    result = {}
    for member in members:
        result[member] = get_bill_statistics(member)
    return result


def render_historical_trends_chart(member: str) -> None:
    """Render a plotly line chart for member's bill history."""
    data = get_historical_data(member)
    if not data:
        st.info("No historical data available yet.")
        return
    
    # Create dates for the x-axis (last N entries)
    n = len(data)
    dates = [f"Month {i+1}" for i in range(n)]
    
    fig = px.line(
        x=dates,
        y=data,
        title=f"{member}'s Bill History",
        markers=True,
        line_shape='linear'
    )
    fig.update_traces(line_color='#e20074', fill='tonexty')
    fig.update_layout(
        xaxis_title="Month",
        yaxis_title="Bill Amount ($)",
        height=300,
        showlegend=False
    )
    st.plotly_chart(fig, use_container_width=True)


def render_all_trends_chart(members: List[str], calc_obj) -> None:
    """Render trend charts for all specified members."""
    if not members:
        st.info("No members with historical data.")
        return
    
    # Create side-by-side subplots
    fig = go.Figure()
    
    for member in members:
        data = get_historical_data(member)
        if data:
            n = len(data)
            dates = [f"Month {i+1}" for i in range(n)]
            fig.add_trace(go.Scatter(
                x=dates,
                y=data,
                mode='lines+markers',
                name=member,
                line=dict(color='#e20074')
            ))
    
    fig.update_layout(
        title="Family Bill History Comparison",
        xaxis_title="Month",
        yaxis_title="Bill Amount ($)",
        height=400,
        hovermode='x unified'
    )
    st.plotly_chart(fig, use_container_width=True)


def export_to_pdf(all_bills: Dict[str, Dict[str, float]], calculator) -> bytes:
    """Export bill data to PDF format."""
    try:
        buffer = io.BytesIO()
        c = pdfcanvas.Canvas(buffer, pagesize=letter)
        c.setTitle("T-Mobile Family Bills")
        c.setAuthor("T-Mobile Family Bill Calculator")

        # Header
        c.setFont("Helvetica-Bold", 16)
        c.drawString(100, 750, "T-Mobile Family Bill Calculator")
        c.setFont("Helvetica", 10)
        c.drawString(100, 735, f"Generated: {date.today().strftime('%B %d, %Y')}")

        # Calculate totals
        total_billed = sum(bill['total'] for bill in all_bills.values())
        avg_bill = total_billed / len(all_bills) if all_bills else 0

        # Table header
        c.setFont("Helvetica-Bold", 10)
        y_position = 700
        c.setFillColor(colors.black)
        c.rect(100, y_position, 500, 12, fill=True)
        c.setFillColor(colors.white)
        c.drawString(100, y_position + 2, "Member")
        c.drawString(200, y_position + 2, "Phone Number")
        c.drawString(350, y_position + 2, "Base Plan")
        c.drawString(450, y_position + 2, "Total")

        y_position = 690
        c.setFont("Helvetica", 9)

        for member, bill in all_bills.items():
            if y_position < 50:
                c.showPage()
                y_position = 750
            c.drawString(100, y_position, member)
            c.drawString(200, y_position, calculator.phone_numbers.get(member, ''))
            c.drawString(350, y_position, format_currency(bill['base_plan']))
            c.drawString(450, y_position, format_currency(bill['total']))
            y_position -= 15

        # Totals row
        c.setFont("Helvetica-Bold", 9)
        c.drawString(100, y_position - 10, "TOTAL:")
        c.drawString(350, y_position - 10, format_currency(total_billed))
        c.drawString(450, y_position - 10, format_currency(avg_bill * len(all_bills)))

        c.showPage()
        c.save()
        buffer.seek(0)
        return buffer.read()

    except Exception as e:
        import logging
        logging.getLogger(__name__).error(f"PDF export error: {e}")
        raise


def create_donut_chart(data, title):
    """Create a donut chart for bill distribution"""
    fig = go.Figure(data=[go.Pie(
        labels=list(data.keys()),
        values=list(data.values()),
        hole=.4,
        marker_colors=px.colors.qualitative.Set3
    )])
    fig.update_layout(
        title=title,
        showlegend=True,
        height=300
    )
    return fig


def create_bar_chart(data, title, color):
    """Create a bar chart for bill breakdown"""
    fig = px.bar(
        x=list(data.keys()),
        y=list(data.values()),
        title=title,
        color=list(data.keys()),
        color_discrete_sequence=[color] * len(data)
    )
    fig.update_layout(
        xaxis_title="Family Members",
        yaxis_title="Amount ($)",
        showlegend=False,
        height=400
    )
    return fig


def get_css_styles() -> str:
    """Return optimized CSS styles for the application."""
    return """
    <style>
    .main-header {
        font-size: 2.5rem;
        color: #e20074;
        text-align: center;
        margin-bottom: 1.5rem;
    }
    @media (max-width: 768px) {
        .main-header {
            font-size: 2rem;
        }
    }
    .member-card {
        padding: 1.5rem;
        border-radius: 10px;
        background-color: #f0f2f6;
        margin: 1rem 0;
        border-left: 5px solid #e20074;
    }
    .total-card {
        background: linear-gradient(45deg, #e20074, #00a2e5);
        color: white;
        padding: 2rem;
        border-radius: 15px;
        text-align: center;
    }
    .metric-card {
        background-color: white;
        padding: 1rem;
        border-radius: 10px;
        box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
        margin: 0.5rem 0;
    }
    .phone-number {
        font-size: 0.9rem;
        color: #666;
        font-style: italic;
    }
    .discount-breakdown {
        background-color: #f8f9fa;
        padding: 1rem;
        border-radius: 5px;
        margin: 0.5rem 0;
    }
    .tmobile-brand {
        color: #e20074;
        font-weight: bold;
    }
    .stButton button {
        width: 100%;
    }
    .stSelectbox > div > div {
        margin-bottom: 0.5rem;
    }
    .stNumberInput > div > div > input {
        text-align: right;
    }
    .stDownloadButton button {
        width: auto;
    }
    </style>
    """


def main() -> None:
    # Apply custom CSS
    st.markdown(get_css_styles(), unsafe_allow_html=True)

    # Header
    st.markdown('<h1 class="main-header">📱 T-Mobile Family Bill Calculator</h1>', unsafe_allow_html=True)

    # Initialize calculator with error handling
    try:
        calculator = TMobileBillCalculator()
    except (ConfigurationError, ValidationError) as e:
        st.error(f"Initialization error: {e}")
        st.info("Using default configuration. Please check the configuration page.")
        calculator = TMobileBillCalculator()
        calculator.load_configuration()  # Force reload with defaults

    # Sidebar for navigation
    st.sidebar.title("Navigation")
    app_mode = st.sidebar.selectbox(
        "Choose View",
        ["📊 Dashboard Overview", "👤 Individual Bills", "📈 Detailed Analysis",
         "⚙️ Bill Configuration", "💰 T-Mobile Discounts", "📤 Export Bills"]
    )

    # Calculate all bills with error handling
    try:
        all_bills = calculator.calculate_all_bills()
    except ValidationError as e:
        st.error(f"Bill calculation error: {e}")
        st.info("Some amounts may be incorrect. Please check the configuration.")
        all_bills = {}
        for member in calculator.family_members:
            all_bills[member] = calculator.calculate_member_bill(member)

    if app_mode == "📊 Dashboard Overview":
        display_dashboard_overview(calculator, all_bills)
    elif app_mode == "👤 Individual Bills":
        display_individual_bills(calculator, all_bills)
    elif app_mode == "📈 Detailed Analysis":
        display_detailed_analysis(calculator, all_bills)
    elif app_mode == "⚙️ Bill Configuration":
        display_bill_configuration(calculator)
    elif app_mode == "💰 T-Mobile Discounts":
        display_discount_breakdown(calculator, all_bills)
    elif app_mode == "📤 Export Bills":
        display_export_section(calculator, all_bills)


# Track bills for historical analysis (called from main)
    track_historical_bill_current: Dict[str, float] = {}
    for member in calculator.family_members:
        track_historical_bill(member, all_bills[member]['total'])
        track_historical_bill_current[member] = all_bills[member]['total']

    # Display historical trends
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Bill Trend Analysis")
        if calculator.family_members:
            stats = get_all_statistics(calculator.family_members)
            for member, s in stats.items():
                if s['count'] > 0:
                    trend_emoji = "📈" if s['trend'] == 'increasing' else "📉" if s['trend'] == 'decreasing' else "→"
                    st.caption(f"{member}: ${s['avg']:.2f} avg, {s['count']} bills, {trend_emoji} {s['trend']}")
    
    with col2:
        st.subheader("Bill Trend Charts")
        if calculator.family_members:
            render_all_trends_chart(calculator.family_members, calculator)
    
    # Validation status
    try:
        calculator.validate_totals(all_bills)
        st.success("✅ Bill validation passed - totals are correct")
    except ValidationError as e:
        st.error(f"❌ {e}")

    # Display plan group configuration
    display_plan_groups(calculator)

    # Main content area - single column on mobile
    st.subheader("Bill Overview")

    # Total bills by member
    member_totals: Dict[str, float] = {member: bill['total'] for member, bill in all_bills.items()}
    fig = create_bar_chart(member_totals, "Total T-Mobile Bill by Family Member", "#e20074")
    st.plotly_chart(fig, use_container_width=True)

    # Two columns for charts on desktop, single on mobile
    col1, col2 = st.columns(2)

    with col1:
        # Base plan distribution
        base_plan_costs: Dict[str, float] = {member: bill['base_plan'] for member, bill in all_bills.items()}
        fig = create_donut_chart(base_plan_costs, "T-Mobile Plan Cost Distribution")
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        # Cost distribution analysis
        total_base: float = sum(bill['base_plan'] for bill in all_bills.values())
        total_features: float = sum(bill['plan_features'] for bill in all_bills.values())
        total_equipment: float = sum(bill['equipment'] for bill in all_bills.values())
        total_protection: float = sum(bill['protection'] for bill in all_bills.values())
        total_one_time: float = sum(bill['one_time_charges'] for bill in all_bills.values())

        cost_data = {
            'Category': ['T-Mobile Plans', 'Plan Features', 'Equipment', 'Protection', 'One-time Charges'],
            'Amount': [total_base, total_features, total_equipment, total_protection, total_one_time]
        }

        df_cost = pd.DataFrame(cost_data)
        fig = px.pie(df_cost, values='Amount', names='Category',
                     title='T-Mobile Overall Cost Distribution',
                     color_discrete_sequence=['#e20074', '#ff6b6b', '#00a2e5', '#7d3c98', '#f39c12'])
        st.plotly_chart(fig, use_container_width=True)

    # Quick summary table with improved formatting
    st.subheader("T-Mobile Bill Summary")
    summary_data = []
    for member, bill in all_bills.items():
        summary_data.append({
            'Member': member,
            'Phone Number': calculator.phone_numbers.get(member, ''),
            'Total': bill['total'],
            'T-Mobile Plan': bill['base_plan'],
            'Plan Features': bill['plan_features'],
            'Equipment': bill['equipment'],
            'Protection': bill['protection'],
            'One-time Charges': bill['one_time_charges']
        })

    df_summary = pd.DataFrame(summary_data)
    formatted_df = df_summary.style.format({
        'Total': '${:.2f}',
        'T-Mobile Plan': '${:.2f}',
        'Plan Features': '${:.2f}',
        'Equipment': '${:.2f}',
        'Protection': '${:.2f}',
        'One-time Charges': '${:.2f}'
    }).apply(lambda row: ['background: #f0f8ff' if row.name % 2 == 0 else '' for _ in row], axis=1)
    st.dataframe(formatted_df, use_container_width=True)


def display_individual_bills(calculator, all_bills) -> None:
    """Display individual T-Mobile bill details with enhanced UX"""

    st.header("👤 Individual T-Mobile Bill Details")

    # Member selector
    selected_member = st.selectbox("Select Family Member", calculator.family_members)

    if selected_member:
        bill = all_bills[selected_member]
        phone_number = calculator.phone_numbers.get(selected_member, '')

        # Create a responsive layout
        col1, col2 = st.columns([1, 2])

        with col1:
            st.markdown(f"""
            <div class="member-card">
                <h3>{selected_member}'s T-Mobile Bill</h3>
                <div class="phone-number">{phone_number}</div>
                <h2 style="color: #e20074; font-size: 2.5rem;">{format_currency(bill['total'])}</h2>
            </div>
            """, unsafe_allow_html=True)

            # Bill breakdown
            st.subheader("T-Mobile Bill Breakdown")

            breakdown_data = {
                'Category': ['T-Mobile Plan', 'Plan Features', 'Equipment', 'Protection', 'One-time Charges', 'Total'],
                'Amount': [
                    bill['base_plan'],
                    bill['plan_features'],
                    bill['equipment'],
                    bill['protection'],
                    bill['one_time_charges'],
                    bill['total']
                ]
            }

            df_breakdown = pd.DataFrame(breakdown_data)
            st.dataframe(
                df_breakdown.style.format({'Amount': '${:.2f}'}).apply(
                    lambda row: ['background: #f0f8ff' if row.name % 2 == 0 else '' for _ in row],
                    axis=1
                ),
                use_container_width=True
            )

        with col2:
            # Visual breakdown donut chart
            categories = ['T-Mobile Plan', 'Plan Features', 'Equipment', 'Protection']
            values = [bill['base_plan'], bill['plan_features'], bill['equipment'], bill['protection']]
            colors = ['#e20074', '#ff6b6b', '#00a2e5', '#7d3c98']

            # Only show pie chart if there are positive values
            if sum(values) > 0:
                fig = go.Figure(data=[go.Pie(
                    labels=categories,
                    values=values,
                    hole=.3,
                    marker_colors=colors
                )])
                fig.update_layout(title=f"{selected_member}'s T-Mobile Cost Distribution")
                st.plotly_chart(fig, use_container_width=True)

            # Information cards with discount/feature breakdown
            discounts = calculator.calculate_discounts(selected_member)
            if discounts > 0:
                st.success(f"**T-Mobile AutoPay Discount:** {format_currency(discounts)}")

            if bill['equipment'] > 0:
                st.warning(f"**T-Mobile Equipment Charges:** {format_currency(bill['equipment'])}")

            if bill['protection'] > 0:
                st.warning(f"**T-Mobile Protection Plan:** {format_currency(bill['protection'])}")

            if bill['plan_features'] > 0:
                st.info(f"**T-Mobile Plan Features:** {format_currency(bill['plan_features'])}")

            if bill['one_time_charges'] != 0:
                charge_type = "T-Mobile Credit" if bill['one_time_charges'] < 0 else "One-time Charges"
                st.info(f"**{charge_type}:** {format_currency(bill['one_time_charges'])}")

            # Base plan cost before discounts
            base_plan_before_discounts = calculator._calculate_base_plan_cost(selected_member)
            if discounts > 0:
                st.caption(f"Base plan before discounts: {format_currency(base_plan_before_discounts)}")


def display_detailed_analysis(calculator, all_bills) -> None:
    """Display detailed T-Mobile bill analysis with enhanced UX"""

    st.header("📈 Detailed T-Mobile Bill Analysis")

    # Create comprehensive dataset for analysis
    analysis_data = []
    for member, bill in all_bills.items():
        analysis_data.append({
            'Member': member,
            'Phone Number': calculator.phone_numbers.get(member, ''),
            'Total': bill['total'],
            'T-Mobile Plan': bill['base_plan'],
            'Plan Features': bill['plan_features'],
            'Equipment': bill['equipment'],
            'Protection': bill['protection'],
            'One-time Charges': bill['one_time_charges'],
            'Plans & Services': bill['plans_and_services']
        })

    df = pd.DataFrame(analysis_data)

    col1, col2 = st.columns(2)

    with col1:
        # Statistics
        st.subheader("T-Mobile Bill Statistics")

        totals = [bill['total'] for bill in all_bills.values()]
        stats_data = {
            'Statistic': ['Minimum Bill', 'Maximum Bill', 'Average Bill', 'Median Bill', 'Standard Deviation'],
            'Value': [
                min(totals),
                max(totals),
                sum(totals) / len(totals) if totals else 0.0,
                pd.Series(totals).median() if len(totals) > 0 else 0.0,
                pd.Series(totals).std() if len(totals) > 1 else 0.0
            ]
        }

        df_stats = pd.DataFrame(stats_data)
        st.dataframe(
            df_stats.style.format({'Value': '${:.2f}'}).apply(
                lambda row: ['background: #f0f8ff' if row.name % 2 == 0 else '' for _ in row],
                axis=1
            ),
            use_container_width=True
        )

    with col2:
        # Discount analysis
        st.subheader("Discount Impact Analysis")

        total_discounts: float = sum(calculator.calculate_discounts(member) for member in calculator.family_members)
        total_plan_before_discounts: float = sum(
            calculator._calculate_base_plan_cost(member) for member in calculator.family_members)
        total_plan_after_discounts: float = sum(bill['base_plan'] for bill in all_bills.values())

        discount_impact = {
            'Stage': ['Before Discounts', 'After Discounts', 'Total Discounts'],
            'Amount': [total_plan_before_discounts, total_plan_after_discounts, total_discounts]
        }

        df_discount_impact = pd.DataFrame(discount_impact)
        fig = px.bar(
            df_discount_impact, x='Stage', y='Amount',
            title='Discount Impact on Plan Costs',
            color='Stage', color_discrete_sequence=['#e20074', '#00a2e5', '#7d3c98']
        )
        st.plotly_chart(fig, use_container_width=True)

    # Monthly trend analysis (placeholder for future enhancement)
    st.subheader("Monthly Trends")
    st.info("💡 Future enhancement: Connect to historical data to show monthly trends and spending patterns")

    # Additional analysis: Cost breakdown comparison
    st.subheader("Cost Breakdown Comparison")
    comparison_data = []
    for member, bill in all_bills.items():
        comparison_data.append({
            'Member': member,
            'Plan Cost': bill['base_plan'],
            'Features': bill['plan_features'],
            'Equipment': bill['equipment'],
            'Protection': bill['protection'],
            'One-time': bill['one_time_charges'],
            'Total': bill['total']
        })

    df_comparison = pd.DataFrame(comparison_data)
    st.dataframe(
        df_comparison.style.format({
            'Plan Cost': '${:.2f}',
            'Features': '${:.2f}',
            'Equipment': '${:.2f}',
            'Protection': '${:.2f}',
            'One-time': '${:.2f}',
            'Total': '${:.2f}'
        }),
        use_container_width=True
    )


def display_discount_breakdown(calculator, all_bills) -> None:
    """Display detailed T-Mobile discount breakdown with enhanced UX"""

    st.header("💰 T-Mobile Discount Breakdown")

    col1, col2 = st.columns(2)

    with col1:
        st.subheader("Individual T-Mobile Discounts")
        discount_data = []
        for member in calculator.family_members:
            discounts = calculator.calculate_discounts(member)
            base_plan = calculator._calculate_base_plan_cost(member)
            final_plan_cost = all_bills[member]['base_plan']

            discount_data.append({
                'Member': member,
                'Phone Number': calculator.phone_numbers.get(member, ''),
                'Base Plan': base_plan,
                'T-Mobile Discounts': discounts,
                'Final Plan Cost': final_plan_cost
            })

        df_discounts = pd.DataFrame(discount_data)
        st.dataframe(
            df_discounts.style.format({
                'Base Plan': '${:.2f}',
                'T-Mobile Discounts': '${:.2f}',
                'Final Plan Cost': '${:.2f}'
            }).apply(
                lambda row: ['background: #f0f8ff' if row.name % 2 == 0 else '' for _ in row],
                axis=1
            ),
            use_container_width=True
        )

    with col2:
        st.subheader("T-Mobile Discount Summary")

        total_discounts: float = sum(calculator.calculate_discounts(member) for member in calculator.family_members)
        total_base_plan: float = sum(calculator._calculate_base_plan_cost(member) for member in calculator.family_members)
        total_final_plan: float = sum(bill['base_plan'] for bill in all_bills.values())

        summary_data = {
            'Metric': ['Total Base Plan Cost', 'Total T-Mobile Discounts', 'Final T-Mobile Plan Cost'],
            'Amount': [total_base_plan, total_discounts, total_final_plan]
        }

        df_summary = pd.DataFrame(summary_data)
        st.dataframe(
            df_summary.style.format({'Amount': '${:.2f}'}).apply(
                lambda row: ['background: #f0f8ff' if row.name % 2 == 0 else '' for _ in row],
                axis=1
            ),
            use_container_width=True
        )

        # T-Mobile discount types breakdown
        st.subheader("T-Mobile Discount Types")
        auto_pay_total: float = float(calculator.discounts_config["auto_pay"]) * len(calculator.family_members)
        legacy_perk_members: List[str] = calculator.discounts_config.get("legacy_tmobile_perk_members", [])
        tmobile_perk_total: float = (
            float(calculator.discounts_config["legacy_tmobile_perk"]) * len(legacy_perk_members)
        )
        line_on_us_members: List[str] = calculator.discounts_config.get("line_on_us_members", [])
        line_on_us_total: float = (
            float(calculator.discounts_config["line_on_us"]) * len(line_on_us_members)
        )

        discount_types = {
            'T-Mobile Discount Type': ['AutoPay', 'Legacy T-Mobile Perk', 'Line On Us'],
            'Amount': [auto_pay_total, tmobile_perk_total, line_on_us_total]
        }

        df_discount_types = pd.DataFrame(discount_types)
        fig = px.pie(
            df_discount_types, values='Amount', names='T-Mobile Discount Type',
            title='T-Mobile Discount Type Distribution',
            color_discrete_sequence=['#e20074', '#00a2e5', '#7d3c98']
        )
        st.plotly_chart(fig, use_container_width=True)

    # Additional discount effectiveness analysis
    st.subheader("Discount Effectiveness")
    effectiveness_data = []
    for member in calculator.family_members:
        base = calculator._calculate_base_plan_cost(member)
        final = all_bills[member]['base_plan']
        discounts = calculator.calculate_discounts(member)
        effectiveness = (discounts / base * 100) if base > 0 else 0.0
        effectiveness_data.append({
            'Member': member,
            'Discount %': effectiveness
        })

    df_effectiveness = pd.DataFrame(effectiveness_data)
    fig = px.bar(
        df_effectiveness, x='Member', y='Discount %',
        title='Discount Effectiveness by Member',
        color='Discount %', color_continuous_scale=['#7d3c98', '#e20074']
    )
    st.plotly_chart(fig, use_container_width=True)


def display_plan_groups_editor(calculator) -> Dict[str, float]:
    """Display and allow modification of plan groups configuration"""
    st.subheader("Family Plan Groups")
    
    plan_groups = {}
    num_groups = st.number_input(
        "Number of plan groups",
        min_value=1,
        max_value=10,
        value=len(calculator.plan_groups),
        help="Number of plan groups to configure"
    )
    
    # Always ensure group_one and group_two exist for backward compatibility
    if "group_one" not in calculator.plan_groups:
        calculator.plan_groups["group_one"] = {"members": calculator.family_members[:1] if calculator.family_members else [], "total_cost": 50.0, "cost_per_member": 50.0}
    if "group_two" not in calculator.plan_groups:
        calculator.plan_groups["group_two"] = {"members": calculator.family_members[1:2] if len(calculator.family_members) > 1 else [], "total_cost": 40.0, "cost_per_member": 40.0}
    
    # Allow adding/removing groups
    for i in range(1, int(num_groups) + 1):
        group_key = f"group_{i}" if i > 2 else f"group_{i}"
        
        cols = st.columns([3, 1, 1])
        with cols[0]:
            members = st.multiselect(
                f"Group {i} members",
                calculator.family_members,
                default=calculator.plan_groups.get(group_key, {}).get("members", []),
                key=f"plan_group_{i}_members"
            )
        with cols[1]:
            total_cost = st.number_input(
                f"Group {i} total",
                value=float(calculator.plan_groups.get(group_key, {}).get("total_cost", 50.0)),
                step=1.0, min_value=0.0,
                key=f"plan_group_{i}_total"
            )
        with cols[2]:
            if st.button(f"Remove Group {i}", key=f"remove_group_{i}"):
                if group_key in calculator.plan_groups:
                    del calculator.plan_groups[group_key]
                    st.rerun()
        
        if members:
            plan_groups[group_key] = {
                "members": members,
                "total_cost": total_cost,
                "cost_per_member": total_cost / len(members) if members else 0.0
            }
    
    # Add new group button
    if st.button("Add New Plan Group"):
        new_key = f"group_{int(num_groups) + 1}"
        calculator.plan_groups[new_key] = {"members": [], "total_cost": 0.0, "cost_per_member": 0.0}
        st.rerun()
    
    return plan_groups

def display_bill_configuration(calculator) -> None:
    """Display and allow modification of T-Mobile bill configuration with enhanced UX"""

    st.header("⚙️ T-Mobile Bill Configuration")
    st.warning("Note: Modifying these values will change how T-Mobile bills are calculated.")
    st.caption("All values are in USD and affect how T-Mobile bills are calculated.")

    # Configuration sections
    with st.form("configuration_form"):
        col1, col2 = st.columns(2)

        with col1:
            st.subheader("Family Plan Groups")
            st.caption("Configure plan groups to split costs between family lines.")
            plan_groups = display_plan_groups_editor(calculator)

        with col2:
            st.subheader("T-Mobile Discount Configuration")
            st.caption("Discounts reduce the base plan cost for selected members.")
            auto_pay = st.number_input(
                "T-Mobile AutoPay Discount",
                value=float(calculator.discounts_config["auto_pay"]),
                step=1.0, min_value=0.0,
                help="AutoPay discount (e.g., $5.00) applied to all family members' base plans"
            )
            tmobile_perk = st.number_input(
                "Legacy T-Mobile Perk",
                value=float(calculator.discounts_config["legacy_tmobile_perk"]),
                step=1.0, min_value=0.0,
                help="Legacy perk discount (e.g., $2.50) for selected family members only"
            )
            line_on_us = st.number_input(
                "T-Mobile Line On Us",
                value=float(calculator.discounts_config["line_on_us"]),
                step=1.0, min_value=0.0,
                help="Line On Us discount (e.g., $10.00) for selected members - fully removes charge"
            )

        # T-Mobile Equipment configuration
        st.subheader("T-Mobile Equipment")
        st.caption("Monthly installment charges for devices and accessories.")
        equip_col1, equip_col2 = st.columns(2)

        with equip_col1:
            iphone_installment = st.number_input(
                "iPhone 16 Installment",
                value=float(calculator.equipment_config["iphone_16_installment"]),
                step=0.5, min_value=0.0,
                help="Monthly iPhone 16 installment amount (e.g., $35.00). Assigns device cost to selected line."
            )
        with equip_col2:
            accessories_installment = st.number_input(
                "Accessories Installment",
                value=float(calculator.equipment_config["accessories_installment"]),
                step=0.5, min_value=0.0,
                help="Monthly accessories installment amount (e.g., $15.00). Assigns accessory cost to selected line."
            )

        # T-Mobile Protection plans
        st.subheader("T-Mobile Protection Plans")
        st.caption("Monthly protection plan charges for covered devices.")
        protection_360 = st.number_input(
            "Protection 360 Tier 5",
            value=float(calculator.protection_plans["protection_360_tier5"]),
            step=1.0, min_value=0.0,
            help="Monthly protection plan cost (e.g., $12.99). Covers selected members' devices."
        )

        # T-Mobile Unlimited Plus
        st.subheader("T-Mobile Plan Features")
        st.caption("Optional plan features beyond base unlimited data.")
        unlimited_plus = st.number_input(
            "T-Mobile Unlimited Plus",
            value=float(calculator.plan_features["unlimited_plus"]["cost"]),
            step=1.0, min_value=0.0,
            help="Monthly Unlimited Plus feature cost (e.g., $15.00). Assigns feature to selected line."
        )

        # One-time adjustments are configured per line without hard-coded identities.
        st.subheader("One-time Charges")
        one_time_charge_values = {}
        charge_columns = st.columns(3)
        for index, member in enumerate(calculator.family_members):
            with charge_columns[index % len(charge_columns)]:
                one_time_charge_values[member] = st.number_input(
                    f"{member} adjustment",
                    value=float(calculator.one_time_charges.get(member, 0.0)),
                    step=0.1,
                    key=f"one_time_charge_{index}",
                    help="Line-specific credit or adjustment (positive or negative)"
                )

        # Update configuration
        if st.form_submit_button("Update T-Mobile Configuration"):
            try:
                # Build plan groups from the editor result
                plan_groups_config = {}
                for group_key, group_data in plan_groups.items():
                    plan_groups_config[group_key] = {
                        "members": group_data["members"],
                        "total_cost": group_data["total_cost"],
                        "cost_per_member": group_data["cost_per_member"]
                    }
                
                new_config = {
                    "family_members": calculator.family_members,
                    "phone_numbers": calculator.phone_numbers,
                    "plan_groups": plan_groups_config,
                    "discounts_config": {
                        "auto_pay": auto_pay,
                        "legacy_tmobile_perk": tmobile_perk,
                        "legacy_tmobile_perk_members": calculator.discounts_config.get("legacy_tmobile_perk_members", []),
                        "line_on_us": line_on_us,
                        "line_on_us_members": calculator.discounts_config.get("line_on_us_members", []),
                        "multi_line_discount": calculator.discounts_config.get("multi_line_discount", 0.0),
                        "multi_line_discount_members": calculator.discounts_config.get("multi_line_discount_members", [])
                    },
                    "equipment_config": {
                        "iphone_16_installment": iphone_installment,
                        "accessories_installment": accessories_installment,
                        "iphone_16_assigned_to": calculator.equipment_config["iphone_16_assigned_to"],
                        "accessories_assigned_to": calculator.equipment_config["accessories_assigned_to"]
                    },
                    "protection_plans": {
                        "protection_360_tier5": protection_360,
                        "protected_members": calculator.protection_plans["protected_members"]
                    },
                    "plan_features": {
                        "unlimited_plus": {
                            "cost": unlimited_plus,
                            "assigned_to": calculator.plan_features["unlimited_plus"]["assigned_to"]
                        }
                    },
                    "one_time_charges": one_time_charge_values,
                    "expected_total_bill": calculator.expected_total_bill
                }

                calculator.save_configuration(new_config)
                calculator.load_configuration()  # Reload with new config
                st.success("✅ T-Mobile configuration updated and saved successfully!")
                st.rerun()

            except Exception as e:
                st.error(f"❌ Error updating configuration: {e}")

    # Configuration management
    st.subheader("Configuration Management")
    col1, col2 = st.columns(2)

    with col1:
        if st.button("Reset to Default Configuration"):
            try:
                default_config = calculator.get_default_config()
                calculator.save_configuration(default_config)
                calculator.load_configuration()
                st.success("✅ Configuration reset to defaults!")
                st.rerun()
            except Exception as e:
                st.error(f"❌ Error resetting configuration: {e}")

    with col2:
        if st.button("Export Configuration"):
            try:
                config_json = json.dumps(calculator.get_default_config(), indent=2)
                st.download_button(
                    label="Download Configuration JSON",
                    data=config_json,
                    file_name="tmobile_config.json",
                    mime="application/json"
                )
            except Exception as e:
                st.error(f"❌ Error exporting configuration: {e}")


def display_export_section(calculator, all_bills) -> None:
    """Display export functionality with enhanced UX"""

    st.header("📤 Export T-Mobile Bills")

    st.info("Export your T-Mobile bill data for sharing, record-keeping, or further analysis.")

    col1, col2, col3 = st.columns(3)

    with col1:
        st.subheader("CSV Export")
        st.write("Download bill data as CSV for use in spreadsheets or other applications.")

        try:
            csv_data = calculator.export_to_csv(all_bills)
            st.download_button(
                label="Download CSV",
                data=csv_data,
                file_name="tmobile_bills.csv",
                mime="text/csv"
            )
        except Exception as e:
            st.error(f"Error generating CSV: {e}")

    with col2:
        st.subheader("Excel Export")
        st.write("Download bill data as Excel spreadsheet with formatted columns.")

        try:
            excel_data = calculator.export_to_excel(all_bills)
            st.download_button(
                label="Download Excel",
                data=excel_data,
                file_name="tmobile_bills.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        except Exception as e:
            st.error(f"Error generating Excel file: {e}")

    with col3:
        st.subheader("PDF Export")
        st.write("Download bill data as PDF report for printing or sharing.")

        try:
            pdf_data = export_to_pdf(all_bills, calculator)
            st.download_button(
                label="Download PDF",
                data=pdf_data,
                file_name="tmobile_bills.pdf",
                mime="application/pdf"
            )
        except Exception as e:
            st.error(f"Error generating PDF: {e}")

    # Preview of exported data with improved formatting
    st.subheader("Data Preview")
    preview_data = []
    for member, bill in all_bills.items():
        preview_data.append({
            'Member': member,
            'Phone Number': calculator.phone_numbers.get(member, ''),
            'Base Plan': bill['base_plan'],
            'Discounts': bill['discounts'],
            'Plan Features': bill['plan_features'],
            'Equipment': bill['equipment'],
            'Protection': bill['protection'],
            'One-time Charges': bill['one_time_charges'],
            'Total': bill['total']
        })

    df_preview = pd.DataFrame(preview_data)
    formatted_preview = df_preview.style.format({
        'Base Plan': '${:.2f}',
        'Discounts': '${:.2f}',
        'Plan Features': '${:.2f}',
        'Equipment': '${:.2f}',
        'Protection': '${:.2f}',
        'One-time Charges': '${:.2f}',
        'Total': '${:.2f}'
    }).apply(
        lambda row: ['background: #f0f8ff' if row.name % 2 == 0 else '' for _ in row],
        axis=1
    )
    st.dataframe(formatted_preview, use_container_width=True)

    # Export summary
    st.subheader("Export Summary")
    total_members = len(all_bills)
    total_billed = sum(bill['total'] for bill in all_bills.values())
    col1, col2 = st.columns(2)
    with col1:
        st.metric("Total Members Exported", total_members)
    with col2:
        st.metric("Total Billed Amount", format_currency(total_billed))


if __name__ == "__main__":
    main()
