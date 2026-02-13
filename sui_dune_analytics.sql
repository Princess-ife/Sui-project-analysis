WITH tvl_history AS (
    SELECT 
        CAST(date_parse(split_part(REPLACE(date, 'T', ' '), ' ', 1), 
             CASE WHEN date LIKE '%/%' THEN '%m/%d/%Y' ELSE '%Y-%m-%d' END) AS DATE) AS day, 
        tvl AS ecosystem_tvl 
    FROM dune.prifea.dataset_sui_tvl_history
),

dex_volume AS (
    SELECT 
        CAST(date_parse(split_part(REPLACE(date, 'T', ' '), ' ', 1), 
             CASE WHEN date LIKE '%/%' THEN '%m/%d/%Y' ELSE '%Y-%m-%d' END) AS DATE) AS day, 
        volume 
    FROM dune.prifea.dataset_sui_dex_volume
),

protocol_history_raw AS (
    SELECT 
        CAST(date_parse(split_part(REPLACE(date, 'T', ' '), ' ', 1), 
             CASE WHEN date LIKE '%/%' THEN '%m/%d/%Y' ELSE '%Y-%m-%d' END) AS DATE) AS day,
        protocol AS protocol_name,
        totalLiquidityUSD AS protocol_tvl, 
        category,
        ROW_NUMBER() OVER (PARTITION BY 
            CAST(date_parse(split_part(REPLACE(date, 'T', ' '), ' ', 1), 
                 CASE WHEN date LIKE '%/%' THEN '%m/%d/%Y' ELSE '%Y-%m-%d' END) AS DATE),
            protocol 
            ORDER BY totalLiquidityUSD DESC) AS rn
    FROM dune.prifea.dataset_sui_protocols_tvl_history
),

protocol_history AS (
    SELECT day, protocol_name, protocol_tvl, category
    FROM protocol_history_raw
    WHERE rn = 1
),

-- Calculation for daily market share
market_shares AS (
    SELECT 
        day,
        protocol_name,
        protocol_tvl,
        -- This sums all protocol TVLs for that specific day
        SUM(protocol_tvl) OVER (PARTITION BY day) as daily_total_protocol_tvl
    FROM protocol_history
)

SELECT
    ph.day AS date,
    ph.protocol_name,
    ph.protocol_tvl,
    -- Calculate percentage: (Individual Protocol TVL / Daily Total) * 100
    (ms.protocol_tvl / NULLIF(ms.daily_total_protocol_tvl, 0)) * 100 AS market_share_percentage,
    ph.category,
    th.ecosystem_tvl,
    dv.volume AS total_dex_volume
FROM protocol_history ph
JOIN market_shares ms ON ph.day = ms.day AND ph.protocol_name = ms.protocol_name
LEFT JOIN tvl_history th ON ph.day = th.day
LEFT JOIN dex_volume dv ON ph.day = dv.day
ORDER BY ph.day DESC, ph.protocol_tvl DESC