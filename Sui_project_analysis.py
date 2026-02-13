import requests
import pandas as pd
import time
from datetime import datetime
import os
import shutil

BASE_URL = "https://api.llama.fi"

def clean_dataframe_for_dune(df, numeric_columns):
   
    for col in df.columns:
        if df[col].dtype == 'object':
            df[col] = df[col].apply(lambda x: str(x) if isinstance(x, (list, dict)) else x)
    
    df = df.drop_duplicates()
    
    for col in numeric_columns:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)
            df[col] = df[col].apply(lambda x: float(x) if x != 0 else 0)
            max_reasonable = 1e12
            df[col] = df[col].apply(lambda x: 0 if x > max_reasonable else x)
    
    for col in df.select_dtypes(include=['object']).columns:
        df[col] = df[col].astype(str).str.strip()
        df[col] = df[col].replace('nan', '')
    
    return df

def get_sui_history():
    url = f"{BASE_URL}/v2/historicalChainTvl/Sui"
    try:
        response = requests.get(url, timeout=10)
        data = response.json()
        df = pd.DataFrame(data)
        df['date'] = pd.to_datetime(df['date'], unit='s')
        df['chain'] = 'Sui'
        df['tvl'] = pd.to_numeric(df['tvl'], errors='coerce').fillna(0)
        return df
    except Exception as e:
        print(f"Error fetching Sui history: {e}")
        return pd.DataFrame()

def get_sui_protocols():
    url = f"{BASE_URL}/protocols"
    try:
        response = requests.get(url, timeout=10)
        all_protocols = response.json()

        sui_protocols = []
        allowed_categories = ['Dexes', 'Lending', 'Derivatives', 'Yield', 'Liquid Staking', 'CDP', 'Liquidity manager']

        for protocol in all_protocols:
            if 'chains' in protocol and 'Sui' in protocol.get('chains', []):
                category = protocol.get('category', 'unknown')
                if category not in allowed_categories:
                    continue
                
                tvl = pd.to_numeric(protocol.get('tvl', 0), errors='coerce')
                tvl = 0 if pd.isna(tvl) else float(tvl)

                sui_protocols.append({
                    'name': protocol.get('name', 'Unknown'),
                    'slug': protocol.get('slug', ''),
                    'chain': 'Sui',
                    'category': category,
                    'tvl': tvl
                })

        print(f"Found {len(sui_protocols)} protocols on Sui")
        return pd.DataFrame(sui_protocols)
    except Exception as e:
        print(f"Error fetching protocols: {e}")
        return pd.DataFrame()

def get_protocol_tvl_history(slug):
    url = f"{BASE_URL}/protocol/{slug}"
    try:
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            
            if 'chainTvls' in data and 'Sui' in data.get('chainTvls', {}):
                tvl_history = data['chainTvls']['Sui'].get('tvl', [])
                
                if tvl_history:
                    df = pd.DataFrame(tvl_history)
                    df['date'] = pd.to_datetime(df['date'], unit='s')
                    df['protocol'] = data.get('name', slug)
                    df['category'] = data.get('category', 'unknown')
                    df['totalLiquidityUSD'] = pd.to_numeric(df.get('totalLiquidityUSD', 0), errors='coerce').fillna(0)
                    return df
        return None
    except Exception as e:
        print(f"  Error for {slug}: {e}")
        return None

def get_sui_dex_volume():
    url = f"{BASE_URL}/overview/dexs/sui"
    try:
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            daily_volume = data.get("totalDataChart", [])
            
            if daily_volume:
                df = pd.DataFrame(daily_volume, columns=["timestamp", "volume"])
                df["date"] = pd.to_datetime(df["timestamp"], unit="s")
                df["volume"] = pd.to_numeric(df["volume"], errors="coerce").fillna(0)
                return df
        return None
    except Exception as e:
        print(f"Error fetching DEX volume: {e}")
        return None

def get_sui_fees():
    url = f"{BASE_URL}/overview/fees/sui"
    try:
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            protocols = data.get("protocols", [])
            
            if protocols:
                df = pd.DataFrame(protocols)
                for col in df.columns:
                    try:
                        df[col] = pd.to_numeric(df[col], errors='coerce')
                    except:
                        pass
                return df
        return None
    except Exception as e:
        print(f"Error fetching fees: {e}")
        return None

def get_sui_lending_overview(slug):
    url = f"{BASE_URL}/protocol/{slug}"
    try:
        response = requests.get(url)
        if response.status_code == 200:
            data = response.json()

            sui_data = data.get('chainTvls', {}).get('Sui', {})

            borrowed = sui_data.get('totalBorrowUsd', 0)
            supplied = sui_data.get('tvl', 0)

            if isinstance(borrowed, list):
                borrowed = borrowed[-1]['totalLiquidityUSD'] if borrowed else 0

            if isinstance(supplied, list):
                supplied = supplied[-1]['totalLiquidityUSD'] if supplied else 0

            borrowed = float(borrowed) if borrowed else 0
            supplied = float(supplied) if supplied else 0

            utilization = (borrowed / supplied * 100) if supplied > 0 else 0

            return {
                "protocol": data.get('name', slug),
                "slug": slug,
                "borrowed": borrowed,
                "supplied": supplied,
                "utilization": utilization
            }
        else:
            return None
    except:
        return None

def build_sui_lending_dataset(protocols_df):
    if protocols_df.empty:
        return pd.DataFrame()
    
    lending_protocols = protocols_df[
        protocols_df["category"].str.contains("Lending", case=False, na=False)
    ]
    
    print(f"Found {len(lending_protocols)} lending protocols")
    
    lending_data = []
    
    for _, row in lending_protocols.iterrows():
        slug = row['slug']
        print(f"  Fetching {row['name']}...")
        data = get_sui_lending_overview(slug)
        
        if data:
            lending_data.append(data)
        
        time.sleep(0.3)
    
    if not lending_data:
        return pd.DataFrame()
    
    df = pd.DataFrame(lending_data)
    
    df['supplied'] = pd.to_numeric(df['supplied'], errors='coerce').fillna(0)
    
    total_supplied = df['supplied'].sum()
    
    if total_supplied > 0:
        df['market_share'] = df['supplied'] / total_supplied * 100
    else:
        df['market_share'] = 0
    
    df = df.sort_values(by='supplied', ascending=False)
    
    return df


if __name__ == "__main__":
    print("=" * 60)
    print("SUI DEFI ECOSYSTEM ANALYSIS")
    print("=" * 60)
    
    print("\n[1/6] Fetching overall Sui TVL history...")
    sui_tvl = get_sui_history()
    if not sui_tvl.empty:
        sui_tvl = clean_dataframe_for_dune(sui_tvl, ['tvl'])
        sui_tvl.to_csv('sui_tvl_history.csv', index=False)
        print(f"  Saved {len(sui_tvl)} rows")
        print(f"  Current TVL: ${sui_tvl.iloc[-1]['tvl']:,.0f}")
    else:
        print("  Failed to fetch TVL data")
    
    print("\n[2/6] Fetching Sui protocols...")
    protocols_df = get_sui_protocols()
    if not protocols_df.empty:
        protocols_df = clean_dataframe_for_dune(protocols_df, ['tvl'])
        protocols_df.to_csv('sui_protocols.csv', index=False)
        print(f"  Saved {len(protocols_df)} protocols")
        print(f"\n  Top 5 by TVL:")
        top5 = protocols_df.nlargest(5, 'tvl')[['name', 'category', 'tvl']]
        for _, row in top5.iterrows():
            print(f"    {row['name']:20s} ({row['category']:15s}) - ${row['tvl']:,.0f}")
    else:
        print("  Failed to fetch protocols")
    
    if not protocols_df.empty:
        print("\n Fetching TVL history for top 15 protocols...")
        all_protocol_tvl = []
        
        top_protocols = protocols_df.nlargest(15, 'tvl')
        
        for _, row in top_protocols.iterrows():
            print(f"  Fetching {row['name']}...")
            protocol_data = get_protocol_tvl_history(row['slug'])
            if protocol_data is not None:
                all_protocol_tvl.append(protocol_data)
            time.sleep(0.3)
        
        if all_protocol_tvl:
            combined_tvl = pd.concat(all_protocol_tvl, ignore_index=True)
            combined_tvl = clean_dataframe_for_dune(combined_tvl, ['totalLiquidityUSD'])
            combined_tvl.to_csv('sui_protocols_tvl_history.csv', index=False)
            print(f"  Saved TVL histories for {len(all_protocol_tvl)} protocols")
        else:
            print("  No protocol TVL data retrieved")
    else:
        print("\n Skipping (no protocols loaded)")
    
    print("\n Fetching DEX volume...")
    dex_volume = get_sui_dex_volume()
    if dex_volume is not None and not dex_volume.empty:
        dex_volume = clean_dataframe_for_dune(dex_volume, ['volume'])
        dex_volume.to_csv('sui_dex_volume.csv', index=False)
        print(f"  Saved {len(dex_volume)} rows")
        latest_volume = dex_volume.iloc[-1]['volume']
        print(f"  Latest 24h volume: ${latest_volume:,.0f}")
    else:
        print("  No DEX volume data available")
    
    print("\n Fetching fees data...")
    fees = get_sui_fees()
    if fees is not None and not fees.empty:
        numeric_cols = [col for col in fees.columns if fees[col].dtype in ['int64', 'float64']]
        fees = clean_dataframe_for_dune(fees, numeric_cols)
        fees.to_csv('sui_fees.csv', index=False)
        print(f"  Saved fees data for {len(fees)} protocols")
    else:
        print("  No fees data available")
    
    if not protocols_df.empty:
        print("\n[6/6] Fetching lending protocols data...")
        lending_data = build_sui_lending_dataset(protocols_df)
        if not lending_data.empty:
            lending_data = clean_dataframe_for_dune(lending_data, ['borrowed', 'supplied', 'utilization', 'market_share'])
            lending_data.to_csv('sui_lending_data.csv', index=False)
            print(f"  Saved lending data")
            print("\n  Top lending protocols:")
            for _, row in lending_data.iterrows():
                print(f"    {row['protocol']:20s} - Supplied: ${row['supplied']:,.0f} | Borrowed: ${row['borrowed']:,.0f} | Util: {row['utilization']:.1f}%")
        else:
            print("  No lending data found")
    else:
        print("\n Skipping (no protocols loaded)")
    
    print("\n" + "=" * 60)
    print("Copying files to Desktop...")
    print("=" * 60)
    
    download_folder = os.path.join(os.path.expanduser("~"), "Desktop", "SUI_Analytics_Data")
    os.makedirs(download_folder, exist_ok=True)

    csv_files = [
        'sui_tvl_history.csv',
        'sui_protocols.csv',
        'sui_protocols_tvl_history.csv',
        'sui_dex_volume.csv',
        'sui_fees.csv',
        'sui_lending_data.csv'
    ]

    for csv_file in csv_files:
        if os.path.exists(csv_file):
            destination = os.path.join(download_folder, csv_file)
            shutil.copy(csv_file, destination)
            print(f"  Copied {csv_file}")
        else:
            print(f"  File not found: {csv_file}")
    
    print("\n" + "=" * 60)
    print("ANALYSIS COMPLETE!")
    print("=" * 60)
    print(f"\nAll files saved to: {download_folder}")
    print("\nGenerated files:")
    print("  sui_tvl_history.csv")
    print("  sui_protocols.csv")
    print("  sui_protocols_tvl_history.csv")
    print("  sui_dex_volume.csv")
    print("  sui_fees.csv")
    print("  sui_lending_data.csv")