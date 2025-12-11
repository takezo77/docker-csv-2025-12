import os
import sqlite3
from flask import Flask, request, render_template, redirect, url_for, session, send_file
from sp_api.api import ProductFees, CatalogItems
from sp_api.base.marketplaces import Marketplaces
from dotenv import load_dotenv
import pandas as pd
import io

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "supersecretkey")

# --- SP-API 認証 ---
credentials = {
    "refresh_token": os.environ.get("LWA_REFRESH_TOKEN"),
    "lwa_app_id": os.environ.get("LWA_APP_ID"),
    "lwa_client_secret": os.environ.get("LWA_CLIENT_SECRET"),
    "aws_access_key": os.environ.get("AWS_ACCESS_KEY"),
    "aws_secret_key": os.environ.get("AWS_SECRET_KEY")
}

PASSWORD = os.environ.get("APP_PASSWORD", "password")

# --- DB 初期化 ---
DB_PATH = "history.db"
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
c = conn.cursor()

# 履歴テーブル
c.execute("""
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asin TEXT,
    title TEXT,
    image_url TEXT,
    price REAL,
    cost REAL,
    total_fee REAL,
    referral_fee REAL,
    fba_fee REAL,
    profit REAL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")

# 仕入れテーブル
c.execute("""
CREATE TABLE IF NOT EXISTS purchases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER,
    asin TEXT,
    title TEXT,
    image_url TEXT,
    price REAL,
    cost REAL,
    profit REAL,
    qty INTEGER,
    total_profit REAL,
    total_cost REAL,
    purchased_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")
conn.commit()

# --- 商品情報取得（タイトル＆画像） ---
def get_product_info(asin):
    try:
        item = CatalogItems(
            marketplace=Marketplaces.JP, credentials=credentials
        ).get_catalog_item(
            asin, includedData=["summaries", "images"]
        ).payload

        title = item.get("summaries", [{}])[0].get("itemName", "商品名なし")
        images = item.get("images", [])
        image_url = images[0]["images"][0]["link"] if images and images[0].get("images") else ""
        return title, image_url
    except:
        return "商品名なし", ""

# ========= index（ASIN 計算画面） =========
@app.route("/", methods=["GET", "POST"])
def index():
    if "logged_in" not in session:
        if request.method == "POST":
            if request.form.get("password") == PASSWORD:
                session["logged_in"] = True
                return redirect(url_for("index"))
            else:
                return render_template("login.html", error="パスワードが違います")
        return render_template("login.html")

    result = None
    error = None

    if request.method == "POST" and "asin" in request.form:
        asin = request.form.get("asin")
        price = float(request.form.get("price"))
        cost = float(request.form.get("cost"))

        try:
            title, image_url = get_product_info(asin)

            pf = ProductFees(marketplace=Marketplaces.JP, credentials=credentials)
            fee_data = pf.get_product_fees_estimate_for_asin(
                asin=asin, price=price, currency="JPY", shipping_price=0, is_fba=True
            ).payload

            # 手数料取得
            total_fee = 0
            referral_fee = 0
            fba_fee = 0

            fees_estimate_result = fee_data.get("FeesEstimateResult", {})
            fees_estimate = fees_estimate_result.get("FeesEstimate", {})

            if fees_estimate:
                total_fee = fees_estimate.get("TotalFeesEstimate", {}).get("Amount", 0)
                for f in fees_estimate.get("FeeDetailList", []):
                    if f.get("FeeType") == "ReferralFee":
                        referral_fee = f.get("FinalFee", {}).get("Amount", 0)
                    if f.get("FeeType") == "FBAFees":
                        fba_fee = f.get("FinalFee", {}).get("Amount", 0)

            profit = price - cost - total_fee

            result = {
                "asin": asin,
                "title": title,
                "image_url": image_url,
                "price": price,
                "cost": cost,
                "total_fee": total_fee,
                "referral_fee": referral_fee,
                "fba_fee": fba_fee,
                "profit": profit
            }

            c.execute("""
                INSERT INTO products (asin, title, image_url, price, cost, total_fee, referral_fee, fba_fee, profit)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (asin, title, image_url, price, cost, total_fee, referral_fee, fba_fee, profit))
            conn.commit()

        except Exception as e:
            error = f"商品情報取得または手数料取得に失敗しました: {e}"

    c.execute("SELECT * FROM products ORDER BY created_at DESC")
    history = c.fetchall()
    return render_template("index.html", result=result, error=error, history=history)

# ========= 仕入れ登録 =========
@app.route("/purchase/<asin>", methods=["POST"])
def purchase(asin):
    qty = int(request.form.get("qty", 1))

    c.execute("""
        SELECT id, asin, title, image_url, price, cost, profit
        FROM products
        WHERE asin = ?
        ORDER BY created_at DESC
        LIMIT 1
    """, (asin,))
    row = c.fetchone()

    if not row:
        return "データが見つかりません"

    product_id, asin, title, image_url, price, cost, profit = row
    total_profit = profit * qty
    total_cost = cost * qty

    c.execute("""
        INSERT INTO purchases (product_id, asin, title, image_url, price, cost, profit, qty, total_profit, total_cost)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (product_id, asin, title, image_url, price, cost, profit, qty, total_profit, total_cost))
    conn.commit()
    return redirect(url_for("purchase_list"))

# ========= 仕入れリスト =========
@app.route("/purchase_list")
def purchase_list():
    df = pd.read_sql("SELECT * FROM purchases ORDER BY purchased_at DESC", conn)
    total_profit = df["total_profit"].sum() if not df.empty else 0
    total_cost = df["total_cost"].sum() if not df.empty else 0
    return render_template("purchase_list.html",
                           purchases=df.to_dict(orient="records"),
                           total_profit=total_profit,
                           total_cost=total_cost)

# ========= CSV出力 =========
@app.route("/purchase_list_csv")
def purchase_list_csv():
    df = pd.read_sql("SELECT * FROM purchases ORDER BY purchased_at DESC", conn)
    output = io.StringIO()
    df.to_csv(output, index=False)
    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        mimetype="text/csv",
        as_attachment=True,
        download_name="purchase_list.csv"
    )

# ========= 削除機能 =========
@app.route("/delete_purchase/<int:pid>")
def delete_purchase(pid):
    c.execute("DELETE FROM purchases WHERE id=?", (pid,))
    conn.commit()
    return redirect(url_for("purchase_list"))

@app.route("/delete/<int:product_id>")
def delete(product_id):
    c.execute("DELETE FROM products WHERE id=?", (product_id,))
    conn.commit()
    return redirect(url_for("index"))

# ========= ログアウト =========
@app.route("/logout")
def logout():
    session.pop("logged_in", None)
    return redirect(url_for("index"))

# ========= 起動 =========
if __name__ == "__main__":
    app.run(debug=True)
