-- SQLite. Source staging includes only business keys and fields used in this analysis.
CREATE TABLE product AS
SELECT CAST(ProductKey AS INTEGER) AS product_id, trim(Category) AS category,
       trim(Subcategory) AS subcategory, cents("Unit Price USD") AS price_cents,
       cents("Unit Cost USD") AS cost_cents FROM raw_products;
CREATE UNIQUE INDEX product_pk ON product(product_id);
CREATE TABLE customer AS SELECT CAST(CustomerKey AS INTEGER) AS customer_id,
       trim(Country) AS country FROM raw_customers;
CREATE UNIQUE INDEX customer_pk ON customer(customer_id);
CREATE TABLE store AS SELECT CAST(StoreKey AS INTEGER) AS store_id,
       CASE WHEN trim(Country)='Online' THEN '线上' ELSE '门店' END AS channel FROM raw_stores;
CREATE UNIQUE INDEX store_pk ON store(store_id);

CREATE TABLE order_line AS
SELECT CAST(s."Order Number" AS INTEGER) AS order_id, CAST(s."Line Item" AS INTEGER) AS line_no,
       iso_date(s."Order Date") AS order_date, c.customer_id, c.country, st.channel,
       p.product_id, p.category, p.subcategory, CAST(s.Quantity AS INTEGER) AS qty,
       CAST(s.Quantity AS INTEGER)*p.price_cents AS gmv_cents,
       CAST(s.Quantity AS INTEGER)*p.cost_cents AS cost_cents
FROM raw_sales s
JOIN customer c ON c.customer_id = CAST(s.CustomerKey AS INTEGER)
JOIN product p ON p.product_id = CAST(s.ProductKey AS INTEGER)
JOIN store st ON st.store_id = CAST(s.StoreKey AS INTEGER);
CREATE UNIQUE INDEX line_pk ON order_line(order_id,line_no);
CREATE INDEX line_customer ON order_line(customer_id);

CREATE TABLE orders AS
SELECT order_id, min(customer_id) AS customer_id, min(order_date) AS order_date,
       min(channel) AS channel, SUM(qty) AS units, SUM(gmv_cents) AS gmv_cents
FROM order_line GROUP BY order_id;

CREATE TABLE customer_rfm AS
WITH snapshot AS (SELECT date(MAX(order_date),'+1 day') AS as_of FROM orders),
rfm AS (
  SELECT customer_id, CAST(julianday(as_of)-julianday(MAX(order_date)) AS INT) AS recency_days,
         COUNT(*) AS frequency, SUM(gmv_cents) AS monetary_cents
  FROM orders CROSS JOIN snapshot GROUP BY customer_id
), cutoff AS (
  SELECT monetary_cents AS p80 FROM rfm ORDER BY monetary_cents
  LIMIT 1 OFFSET (SELECT (COUNT(*)*8+9)/10-1 FROM rfm)
)
SELECT rfm.*, p80 AS p80_cents,
       CASE WHEN frequency>=2 AND monetary_cents>=p80 AND recency_days<=365 THEN '活跃高价值'
            WHEN frequency>=2 AND monetary_cents>=p80 THEN '待唤回高价值'
            WHEN frequency>=2 THEN '其他复购'
            WHEN recency_days<=365 THEN '近期单购'
            ELSE '沉默单购' END AS segment
FROM rfm CROSS JOIN cutoff;

CREATE VIEW overview AS
SELECT COUNT(*) AS orders, COUNT(DISTINCT customer_id) AS buyers, SUM(gmv_cents)/100.0 AS gmv_usd,
       ROUND(SUM(gmv_cents)/100.0/COUNT(*),2) AS aov_usd,
       (SELECT COUNT(*) FROM customer_rfm WHERE frequency>=2) AS repeat_buyers,
       (SELECT AVG(frequency>=2) FROM customer_rfm) AS repeat_rate FROM orders;

CREATE VIEW monthly AS
WITH totals AS (
 SELECT substr(order_date,1,7) AS month, COUNT(*) AS orders,
        COUNT(DISTINCT customer_id) AS buyers, SUM(gmv_cents) AS amount FROM orders GROUP BY month
), compared AS (
 SELECT t.*, prev.amount AS prior_amount, prev.orders AS prior_orders
 FROM totals t LEFT JOIN totals prev ON prev.month=strftime('%Y-%m',t.month||'-01','-1 month')
)
SELECT month,orders,buyers,amount/100.0 AS gmv_usd, ROUND(amount/100.0/orders,2) AS aov_usd,
       1.0*amount/NULLIF(prior_amount,0)-1 AS mom,1.0*orders/NULLIF(prior_orders,0)-1 AS order_mom,
       CASE WHEN month=substr((SELECT MAX(order_date) FROM orders),1,7)
              AND (SELECT MAX(order_date) FROM orders)<date(month||'-01','+1 month','-1 day')
            THEN 1 ELSE 0 END AS partial_month FROM compared;
CREATE VIEW category_performance AS
SELECT category, COUNT(DISTINCT order_id) AS orders, SUM(qty) AS units,
       SUM(gmv_cents)/100.0 AS gmv_usd,
       1.0*SUM(gmv_cents)/(SELECT SUM(gmv_cents) FROM order_line) AS gmv_share,
       SUM(gmv_cents-cost_cents)/100.0 AS gross_profit_est_usd
FROM order_line GROUP BY category ORDER BY gmv_usd DESC,category;

CREATE VIEW segments AS
SELECT segment,COUNT(*) AS buyers,SUM(frequency) AS orders,SUM(monetary_cents)/100.0 AS gmv_usd,
       COUNT(*)*1.0/(SELECT COUNT(*) FROM customer_rfm) AS buyer_share,
       SUM(monetary_cents)*1.0/(SELECT SUM(monetary_cents) FROM customer_rfm) AS gmv_share
FROM customer_rfm GROUP BY segment ORDER BY gmv_usd DESC;
CREATE VIEW high_value_customers AS
SELECT customer_id, segment, recency_days, frequency, monetary_cents/100.0 AS gmv_usd
FROM customer_rfm WHERE segment IN ('活跃高价值','待唤回高价值')
ORDER BY monetary_cents DESC,customer_id;
