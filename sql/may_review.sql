-- Latest May with a complete prior month and prior-year comparison.
WITH channel_month AS (
    SELECT substr(order_date,1,7) AS month, channel, count(*) AS orders,
           sum(gmv_cents) AS amount
    FROM orders GROUP BY month, channel
)
SELECT cur.month, cur.channel, cur.orders AS may_orders, prev.orders AS april_orders,
       cur.amount/100.0 AS may_gmv_usd, prev.amount/100.0 AS april_gmv_usd,
       last_year.amount/100.0 AS prior_may_gmv_usd,
       (cur.amount-prev.amount)/100.0 AS increment_usd,
       (cur.amount-prev.amount)*1.0/SUM(cur.amount-prev.amount) OVER () AS increment_share,
       cur.amount*1.0/NULLIF(last_year.amount,0)-1 AS yoy
FROM channel_month cur
JOIN channel_month prev ON prev.channel=cur.channel AND prev.month=strftime('%Y-%m',cur.month||'-01','-1 month')
JOIN channel_month last_year ON last_year.channel=cur.channel AND last_year.month=strftime('%Y-%m',cur.month||'-01','-1 year')
WHERE cur.month=(SELECT MAX(month) FROM monthly WHERE substr(month,6,2)='05' AND partial_month=0)
ORDER BY increment_usd DESC;
