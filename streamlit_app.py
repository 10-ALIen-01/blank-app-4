import streamlit as st
import re
from datetime import datetime
import xml.etree.ElementTree as ET
from xml.dom import minidom

def parse_iftmin(iftmin_code):
    """Parse IFTMIN EDI code and extract all relevant information"""
    
    # Remove UNA segment if present and clean the code
    if iftmin_code.startswith('UNA'):
        lines = iftmin_code.split("'")
        iftmin_code = "'".join(lines[1:])
    
    segments = iftmin_code.split("'")
    parsed_data = {
        'header': {},
        'shipments': [],
        'current_shipment': {}
    }
    
    current_package = {}
    in_package = False
    
    for segment in segments:
        if not segment.strip():
            continue
            
        elements = segment.split('+')
        segment_id = elements[0]
        
        # Header information
        if segment_id == 'UNB':
            parsed_data['header']['message_date'] = elements[4] if len(elements) > 4 else ''
        elif segment_id == 'BGM':
            parsed_data['header']['manifest_number'] = elements[2] if len(elements) > 2 else ''
        elif segment_id == 'DTM':
            if len(elements) > 1:
                qualifier = elements[1].split(':')[0] if ':' in elements[1] else elements[1]
                if qualifier == '9':
                    parsed_data['header']['manifest_create_date'] = elements[1].split(':')[1] if ':' in elements[1] else ''
        elif segment_id == 'CUX':
            if len(elements) > 1:
                parsed_data['header']['currency'] = elements[1].split(':')[1] if ':' in elements[1] else elements[1]
        elif segment_id == 'LOC' and elements[1] == '198':
            parsed_data['header']['warehouse_location'] = elements[2] if len(elements) > 2 else ''
        
        # Ship From Address
        elif segment_id == 'NAD' and elements[1] == 'SF':
            if len(elements) > 4:
                address_parts = elements[4].split(':')
                parsed_data['header']['ship_from'] = {
                    'name': elements[3] if len(elements) > 3 else '',
                    'address_line1': address_parts[0] if len(address_parts) > 0 else '',
                    'address_line2': address_parts[1] if len(address_parts) > 1 else '',
                    'city': elements[5] if len(elements) > 5 else '',
                    'state': elements[6] if len(elements) > 6 else '',
                    'zip': elements[7] if len(elements) > 7 else '',
                    'country': elements[8] if len(elements) > 8 else ''
                }
        
        # Start of new shipment
        elif segment_id == 'GID':
            if in_package and current_package:
                if 'current_shipment' in parsed_data and parsed_data['current_shipment']:
                    parsed_data['current_shipment']['packages'].append(current_package.copy())
                current_package = {}
            
            package_number = elements[1] if len(elements) > 1 else '1'
            if package_number == '1':
                if parsed_data['current_shipment']:
                    parsed_data['shipments'].append(parsed_data['current_shipment'].copy())
                parsed_data['current_shipment'] = {
                    'packages': [],
                    'cost_info': {},
                    'consignee': {}
                }
            in_package = True
        
        # Consignee Information
        elif segment_id == 'NAD' and elements[1] == 'CN':
            if len(elements) > 3:
                parsed_data['current_shipment']['consignee'] = {
                    'name': elements[3] if len(elements) > 3 else '',
                    'address_line1': elements[4] if len(elements) > 4 else '',
                    'address_line2': elements[5] if len(elements) > 5 else '',
                    'city': elements[6] if len(elements) > 6 else '',
                    'state': elements[7] if len(elements) > 7 else '',
                    'zip': elements[8] if len(elements) > 8 else '',
                    'country': elements[9] if len(elements) > 9 else ''
                }
        
        # Monetary amounts
        elif segment_id == 'MOA':
            if len(elements) > 1:
                qualifier = elements[1].split(':')[0] if ':' in elements[1] else elements[1]
                amount = elements[1].split(':')[1] if ':' in elements[1] else (elements[2] if len(elements) > 2 else '0')
                
                if qualifier == 'ZZZ':
                    parsed_data['current_shipment']['cost_info']['freight_cost'] = amount
                elif qualifier == '40':
                    parsed_data['current_shipment']['cost_info']['value_of_goods'] = amount
        
        # References
        elif segment_id == 'RFF':
            if len(elements) > 1:
                ref_type = elements[1].split(':')[0] if ':' in elements[1] else elements[1]
                ref_value = elements[1].split(':')[1] if ':' in elements[1] else (elements[2] if len(elements) > 2 else '')
                
                if ref_type == 'TB':
                    parsed_data['current_shipment']['customer_order_number'] = ref_value
                elif ref_type == 'TE':
                    parsed_data['current_shipment']['consignee']['phone'] = ref_value
                elif ref_type == 'IV':
                    current_package['encrypted_shipment_id'] = ref_value
        
        # Package dimensions and weight
        elif segment_id == 'MEA':
            if len(elements) > 1:
                qualifier = elements[1]
                if qualifier == 'WT' and elements[2] == 'G':  # Gross weight
                    if len(elements) > 4:
                        current_package['actual_weight'] = elements[4].split(':')[1] if ':' in elements[4] else elements[4]
                elif qualifier == 'WX' and elements[2] == 'B':  # Declared weight
                    if len(elements) > 4:
                        current_package['declared_weight'] = elements[4].split(':')[1] if ':' in elements[4] else elements[4]
        
        # Package dimensions
        elif segment_id == 'DIM':
            if len(elements) > 4:
                dim_parts = elements[4].split(':')
                if len(dim_parts) >= 3:
                    current_package['dimensions'] = {
                        'length': dim_parts[0],
                        'width': dim_parts[1],
                        'height': dim_parts[2]
                    }
        
        # Dates
        elif segment_id == 'DTM':
            if len(elements) > 1:
                qualifier = elements[1].split(':')[0] if ':' in elements[1] else elements[1]
                date_value = elements[1].split(':')[1] if ':' in elements[1] else (elements[2] if len(elements) > 2 else '')
                
                if qualifier == '17':
                    current_package['scheduled_delivery_date'] = date_value
                elif qualifier == '200':
                    current_package['scheduled_pickup_date'] = date_value
        
        # Product information
        elif segment_id == 'PCI':
            if len(elements) > 6:
                current_package['item_info'] = {
                    'harmonized_tariff': elements[3] if len(elements) > 3 else '',
                    'country_of_origin': elements[4] if len(elements) > 4 else '',
                    'quantity': elements[5] if len(elements) > 5 else '',
                    'unit_price': elements[6].split(':')[1] if ':' in elements[6] else elements[6]
                }
        
        elif segment_id == 'RFF' and len(elements) > 1:
            ref_type = elements[1].split(':')[0] if ':' in elements[1] else elements[1]
            ref_value = elements[1].split(':')[1] if ':' in elements[1] else (elements[2] if len(elements) > 2 else '')
            
            if ref_type == 'VP':
                if 'items' not in current_package:
                    current_package['items'] = []
                current_package['items'].append({'asin': ref_value})
    
    # Add the last shipment and package
    if in_package and current_package:
        if 'current_shipment' in parsed_data and parsed_data['current_shipment']:
            parsed_data['current_shipment']['packages'].append(current_package.copy())
    
    if parsed_data['current_shipment']:
        parsed_data['shipments'].append(parsed_data['current_shipment'].copy())
    
    return parsed_data

def format_date(edi_date, format_type="102"):
    """Convert EDI date format to readable format"""
    if not edi_date:
        return ""
    
    try:
        if format_type == "102":  # CCYYMMDD
            return f"{edi_date[:4]}-{edi_date[4:6]}-{edi_date[6:8]}"
        elif format_type == "203":  # CCYYMMDDHHMM
            return f"{edi_date[:4]}-{edi_date[4:6]}-{edi_date[6:8]} {edi_date[8:10]}:{edi_date[10:12]}"
        else:
            return edi_date
    except:
        return edi_date

def create_shipping_label_display(parsed_data):
    """Create a shipping label display from parsed data"""
    
    display_html = """
    <style>
    .shipping-label {
        border: 2px solid #333;
        padding: 20px;
        margin: 10px 0;
        border-radius: 10px;
        background: white;
        font-family: Arial, sans-serif;
    }
    .label-header {
        background: #ff9900;
        color: white;
        padding: 10px;
        border-radius: 5px;
        margin-bottom: 15px;
        text-align: center;
        font-weight: bold;
    }
    .section {
        margin: 15px 0;
        padding: 10px;
        border: 1px solid #ddd;
        border-radius: 5px;
    }
    .section-title {
        font-weight: bold;
        color: #ff9900;
        margin-bottom: 8px;
    }
    .package {
        background: #f9f9f9;
        padding: 10px;
        margin: 10px 0;
        border-left: 4px solid #ff9900;
    }
    </style>
    """
    
    for i, shipment in enumerate(parsed_data['shipments']):
        display_html += f"""
        <div class="shipping-label">
            <div class="label-header">SHIPPING LABEL #{i+1}</div>
            
            <div class="section">
                <div class="section-title">SHIP FROM</div>
                <div><strong>Name:</strong> {parsed_data['header'].get('ship_from', {}).get('name', 'N/A')}</div>
                <div><strong>Address:</strong> {parsed_data['header'].get('ship_from', {}).get('address_line1', 'N/A')}</div>
                <div><strong>City:</strong> {parsed_data['header'].get('ship_from', {}).get('city', 'N/A')}</div>
                <div><strong>ZIP:</strong> {parsed_data['header'].get('ship_from', {}).get('zip', 'N/A')}</div>
                <div><strong>Country:</strong> {parsed_data['header'].get('ship_from', {}).get('country', 'N/A')}</div>
            </div>
            
            <div class="section">
                <div class="section-title">SHIP TO (CONSIGNEE)</div>
                <div><strong>Name:</strong> {shipment.get('consignee', {}).get('name', 'N/A')}</div>
                <div><strong>Address Line 1:</strong> {shipment.get('consignee', {}).get('address_line1', 'N/A')}</div>
                <div><strong>Address Line 2:</strong> {shipment.get('consignee', {}).get('address_line2', 'N/A')}</div>
                <div><strong>City:</strong> {shipment.get('consignee', {}).get('city', 'N/A')}</div>
                <div><strong>State:</strong> {shipment.get('consignee', {}).get('state', 'N/A')}</div>
                <div><strong>ZIP:</strong> {shipment.get('consignee', {}).get('zip', 'N/A')}</div>
                <div><strong>Country:</strong> {shipment.get('consignee', {}).get('country', 'N/A')}</div>
                <div><strong>Phone:</strong> {shipment.get('consignee', {}).get('phone', 'N/A')}</div>
            </div>
            
            <div class="section">
                <div class="section-title">ORDER INFORMATION</div>
                <div><strong>Customer Order:</strong> {shipment.get('customer_order_number', 'N/A')}</div>
                <div><strong>Freight Cost:</strong> {shipment.get('cost_info', {}).get('freight_cost', 'N/A')} {parsed_data['header'].get('currency', '')}</div>
                <div><strong>Goods Value:</strong> {shipment.get('cost_info', {}).get('value_of_goods', 'N/A')} {parsed_data['header'].get('currency', '')}</div>
            </div>
        """
        
        for j, package in enumerate(shipment.get('packages', [])):
            display_html += f"""
            <div class="package">
                <div class="section-title">PACKAGE #{j+1}</div>
                <div><strong>Encrypted Shipment ID:</strong> {package.get('encrypted_shipment_id', 'N/A')}</div>
                <div><strong>Declared Weight:</strong> {package.get('declared_weight', 'N/A')} KG</div>
                <div><strong>Actual Weight:</strong> {package.get('actual_weight', 'N/A')} KG</div>
                <div><strong>Dimensions:</strong> {package.get('dimensions', {}).get('length', 'N/A')} x {package.get('dimensions', {}).get('width', 'N/A')} x {package.get('dimensions', {}).get('height', 'N/A')} cm</div>
                <div><strong>Scheduled Delivery:</strong> {format_date(package.get('scheduled_delivery_date', ''))}</div>
            """
            
            if package.get('items'):
                display_html += "<div><strong>Items:</strong><ul>"
                for item in package.get('items', []):
                    display_html += f"<li>ASIN: {item.get('asin', 'N/A')}</li>"
                display_html += "</ul></div>"
            
            display_html += "</div>"
        
        display_html += "</div>"
    
    return display_html

def main():
    st.set_page_config(page_title="IFTMIN Decoder", page_icon="📦", layout="wide")
    
    st.title("📦 IFTMIN EDI Code Decoder")
    st.markdown("Decode IFTMIN shipping codes into readable shipping labels")
    
    # Sample data
    sample_iftmin = """UNA:+,? 'UNB+UNOC:3+5450534000000:14+MNGMFN:14+251012:2119+2243214++++1+EANCOM'UNH+1+IFTMIN:D:01A:UN:EAN008'BGM+87+1027210249605003+9'DTM+9:202510122119:203'DTM+10:20251012:102'TSR+1+5+4'CUX+2:EUR'FTX+DIN'CNT+2:4'CNT+7:6,0'CNT+8:2'CNT+12:48.85'TOD++PP'LOC+198+WTAM'RFF+ADJ:UNKW'RFF+CN:1027210249605003'RFF+IV:T17JKcFLN'RFF+DM:1'RFF+EQ:1'NAD+SF+::9++WTAM+Organize Deri Sanayi Bolgesi, Nokra:caddesi 1/A carsibasi Kozmetik Tuzl+Istanbul+Istanbul+34956+TR'NAD+IV+5450534005821::9++AMAZON EU SARL:SUCCURSALE FRANCAISE+67 BOULEVARD DU GENERAL LECLERC+CLICHY++92110+FR'CTA+TR'COM+0161081000:TE'RFF+VA:FR12487773327'GID+1+3:PK'TMD+9:MNG_EXPD_DOM'LOC+7+Karaman'LOC+14+NO:ZZZ:ZZZ:RESIDENTIAL'LOC+25+Turkey'LOC+193+MNG-TR-WTAM'MOA+ZZZ:58,28'MOA+141:0'MOA+40:4306'MOA+64:0'MOA+189:0'MOA+67:0'MOA+22:0'MOA+101:0'FTX+AAR++DDU'FTX+AAH++PERM'NAD+SE+0000000000000::9+n/a+notelephonenumber:noemailaddress+n/a+nocityname'NAD+CN++Serdar şen++Ahi Osman mahallesi İsmetpaşa caddesi no 20:Vakıflar bankası karaman şubesi::Merkez+Karaman+Ahiosman Mh.+70100+TR'MEA+WT+G+KG:.00'MEA+WX+B+KG:3.00'DIM+2+CMT:10.0:50.0:12.0'RFF+IV:T17JKcFLN_1'DTM+17:20251016:102'DTM+200:20251013110500'DTM+3:20251210:102'RFF+CR:ZR225795'RFF+TE:5056029192'RFF+TB:408-0345563-5568353'RFF+ANT:noemailaddress'PCI+ZZZ+Unknown:0000.00.0000:TR:1:EA:697,60:697,60'RFF+VP:B0BGYCT97V'PCI+ZZZ+Unknown:0000.00.0000:TR:1:EA:697,60:697,60'RFF+VP:B0BGYB4YZR'PCI+ZZZ+Unknown:0000.00.0000:TR:1:EA:697,60:697,60'RFF+VP:B0BGYD1VWC'GID+2+1:PK'TMD+9:MNG_EXPD_DOM'LOC+7+Adana'LOC+25+Turkey'LOC+193+MNG-TR-WTAM'MOA+ZZZ:58,28'MOA+141:0'MOA+40:579'MOA+64:0'MOA+189:0'MOA+67:0'MOA+22:0'MOA+101:0'FTX+AAR++DDU'FTX+AAH++PERM'NAD+SE+0000000000000::9+n/a+notelephonenumber:noemailaddress+n/a+nocityname'NAD+CN++Eda sevinç aslan++77096:4 4/14::Çukurova+Adana+Huzurevleri Mh.+01360+TR'MEA+WT+G+KG:.00'MEA+WX+B+KG:3.00'DIM+2+CMT:10.0:50.0:12.0'RFF+IV:Tg3FWHFHN_1'DTM+17:20251017:102'DTM+200:20251013110500'DTM+3:20251210:102'RFF+CR:ZR225841'RFF+TE:5396259870'RFF+TB:171-7446338-1849142'RFF+ANT:noemailaddress'PCI+ZZZ+Unknown:0000.00.0000:TR:1:EA:281,60:281,60'RFF+VP:B0BBVTV2NK'UNT+89+1'UNZ+1+2243214'"""
    
    # Input section
    col1, col2 = st.columns([3, 1])
    
    with col1:
        iftmin_input = st.text_area(
            "Paste IFTMIN Code Here:",
            value=sample_iftmin,
            height=200,
            help="Paste your IFTMIN EDI code in the box above"
        )
    
    with col2:
        st.markdown("### Quick Actions")
        use_sample = st.button("Use Sample Data")
        clear_data = st.button("Clear Data")
        
        if clear_data:
            iftmin_input = ""
        if use_sample:
            iftmin_input = sample_iftmin
    
    # Process button
    if st.button("🚀 Decode IFTMIN Code", type="primary"):
        if iftmin_input.strip():
            with st.spinner("Decoding IFTMIN code..."):
                try:
                    # Parse the IFTMIN code
                    parsed_data = parse_iftmin(iftmin_input)
                    
                    # Display results in tabs
                    tab1, tab2, tab3 = st.tabs(["📋 Shipping Labels", "🔍 Raw Data", "📊 Summary"])
                    
                    with tab1:
                        st.markdown("### Generated Shipping Labels")
                        display_html = create_shipping_label_display(parsed_data)
                        st.markdown(display_html, unsafe_allow_html=True)
                    
                    with tab2:
                        st.markdown("### Parsed Raw Data")
                        st.json(parsed_data)
                    
                    with tab3:
                        st.markdown("### Shipment Summary")
                        total_shipments = len(parsed_data.get('shipments', []))
                        total_packages = sum(len(shipment.get('packages', [])) for shipment in parsed_data.get('shipments', []))
                        
                        col1, col2, col3 = st.columns(3)
                        with col1:
                            st.metric("Total Shipments", total_shipments)
                        with col2:
                            st.metric("Total Packages", total_packages)
                        with col3:
                            currency = parsed_data.get('header', {}).get('currency', 'N/A')
                            st.metric("Currency", currency)
                        
                        # Warehouse information
                        st.markdown("#### Warehouse Information")
                        warehouse = parsed_data.get('header', {}).get('warehouse_location', 'N/A')
                        ship_from = parsed_data.get('header', {}).get('ship_from', {})
                        st.write(f"**Warehouse Location:** {warehouse}")
                        st.write(f"**Ship From:** {ship_from.get('name', 'N/A')}")
                        st.write(f"**Address:** {ship_from.get('address_line1', 'N/A')}, {ship_from.get('city', 'N/A')}")
                
                except Exception as e:
                    st.error(f"Error decoding IFTMIN code: {str(e)}")
                    st.info("Please check if the IFTMIN code is properly formatted.")
        else:
            st.warning("Please enter an IFTMIN code to decode.")

    # Instructions
    with st.expander("📖 How to use this decoder"):
        st.markdown("""
        ### Instructions:
        1. **Paste IFTMIN Code**: Copy and paste your IFTMIN EDI code into the text area
        2. **Decode**: Click the 'Decode IFTMIN Code' button to process the data
        3. **View Results**: Check the different tabs to see:
           - **Shipping Labels**: Formatted shipping labels for each shipment
           - **Raw Data**: Complete parsed data structure
           - **Summary**: Overview of shipment statistics
        
        ### What is IFTMIN?
        IFTMIN (International Forwarding and Transport Merged Inward Message) is an EDIFACT message 
        used in logistics and transportation for shipping instructions and manifests.
        
        ### Supported Data:
        - Ship from/to addresses
        - Package dimensions and weights
        - Customer order information
        - Monetary amounts
        - Delivery schedules
        - Product information (ASINs)
        """)

if __name__ == "__main__":
    main()
