import os
from flask import Flask, request, render_template, redirect, url_for, session
from sp_api.api import ProductFees
from sp_api.base.marketplaces import Marketplaces

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "supersecretkey")  # セッション用の秘密鍵

# 環境変数からSP-API credentialsを取得
credentials = {
    "refresh_token": os.environ.get("REFRESH_TOKEN"),
    "lwa_app_id": os.environ.get("LWA_APP_ID"),
    "lwa_client_secret": os.environ.get("LWA_CLIENT_SECRET"),
    "aws_access_key": os.environ.get("AWS_ACCESS_KEY"),
    "aws_secret_key": os.environ.get("AWS_SECRET_KEY")
}

# 簡易パスワード設定
PASSWORD = os.environ.get("APP_PASSWORD", "mypassword")  # 環境変数で安全に設定可能

@app.route("/", methods=["GET", "POST"])
def index():
    # パスワードチェック
    if "logged_in" not in session:
        if request.method == "POST":
            password = request.form.get("password")
            if password == PASSWORD:
                session["logged_in"] = True
                return redirect(url_for("index"))
            else:
                error = "パスワードが違います"
                return render_template("login.html", error=error)
        return render_template("login.html")

    result = None
    error = None
    if request.method == "POST" and "jan_or_asin" in request.form:
        jan_or_asin = request.form.get("jan_or_asin")
        price = float(request.form.get("price"))
        cost = float(request.form.get("cost"))

        try:
            pf = ProductFees(marketplace=Marketplaces.JP, credentials=credentials)
            asin = jan_or_asin  # とりあえずASINとして使う

            fees_result = pf.get_product_fees_estimate_for_asin(
                asin=asin,
                price=price,
                currency="JPY",
                shipping_price=0,
                is_fba=True
            )

            fees_data = fees_result.payload.get("FeesEstimateResult", {}).get("FeesEstimate", {})
            total_fee = fees_data.get("TotalFeesEstimate", {}).get("Amount", 0)
            fee_list = fees_data.get("FeeDetailList", [])

            referral_fee = next((f['FinalFee']['Amount'] for f in fee_list if f['FeeType'] == "ReferralFee"), 0)
            fba_fee = next((f['FinalFee']['Amount'] for f in fee_list if f['FeeType'] == "FBAFees"), 0)
            profit = price - cost - total_fee

            result = {
                "total_fee": total_fee,
                "referral_fee": referral_fee,
                "fba_fee": fba_fee,
                "profit": profit
            }

        except Exception as e:
            error = f"手数料取得に失敗しました: {e}"

    return render_template("index.html", result=result, error=error)

@app.route("/logout")
def logout():
    session.pop("logged_in", None)
    return redirect(url_for("index"))

if __name__ == "__main__":
    app.run(debug=True)
