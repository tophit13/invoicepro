from flask import (Flask, request, render_template, session,
                   redirect, url_for, flash, abort)
from functools import wraps
from dotenv import load_dotenv
import os
import stripe
import invoice_db as db

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("INVOICE_SECRET", "inv-secret-change-me-please")

db.init_db()


# ── helpers ───────────────────────────────────────────────────────────────────

def _stripe_key():
    s = db.get_settings()
    return os.getenv("STRIPE_SK", s.get("stripe_sk", ""))


def login_required(f):
    @wraps(f)
    def inner(*args, **kwargs):
        if not session.get("inv_admin"):
            return redirect(url_for("inv_login"))
        return f(*args, **kwargs)
    return inner


# ── auth ──────────────────────────────────────────────────────────────────────

@app.route("/invoices/login", methods=["GET", "POST"])
def inv_login():
    if request.method == "POST":
        s = db.get_settings()
        if request.form.get("password") == s.get("admin_password", "admin123"):
            session["inv_admin"] = True
            return redirect(url_for("inv_dashboard"))
        flash("Wrong password", "error")
    return render_template("inv_login.html")


@app.route("/invoices/logout")
def inv_logout():
    session.pop("inv_admin", None)
    return redirect(url_for("inv_login"))


# ── dashboard ─────────────────────────────────────────────────────────────────

@app.route("/")
@app.route("/invoices/")
@app.route("/invoices")
@login_required
def inv_dashboard():
    s = db.get_settings()
    tab = request.args.get("tab", "invoices")
    invoices = db.list_documents("invoice")
    proposals = db.list_documents("proposal")

    # stats
    outstanding = sum(
        db.calc_totals(db.get_document(inv["id"])[1], inv["tax_rate"])[2]
        for inv in invoices if inv["status"] in ("sent", "viewed", "draft")
    )
    paid = sum(
        db.calc_totals(db.get_document(inv["id"])[1], inv["tax_rate"])[2]
        for inv in invoices if inv["status"] == "paid"
    )

    return render_template("inv_dashboard.html",
                           settings=s, tab=tab,
                           invoices=invoices, proposals=proposals,
                           outstanding=outstanding, paid=paid)


# ── create ────────────────────────────────────────────────────────────────────

@app.route("/invoices/new")
@login_required
def inv_new():
    doc_id = db.create_document("invoice")
    return redirect(url_for("inv_edit", doc_id=doc_id))


@app.route("/proposals/new")
@login_required
def pro_new():
    doc_id = db.create_document("proposal")
    return redirect(url_for("inv_edit", doc_id=doc_id))


# ── edit ──────────────────────────────────────────────────────────────────────

@app.route("/invoices/edit/<doc_id>", methods=["GET", "POST"])
@login_required
def inv_edit(doc_id):
    s = db.get_settings()
    doc, items = db.get_document(doc_id)
    if not doc:
        abort(404)

    if request.method == "POST":
        descs = request.form.getlist("desc[]")
        qtys  = request.form.getlist("qty[]")
        rates = request.form.getlist("rate[]")
        line_items = [
            {"description": d, "qty": q, "rate": r}
            for d, q, r in zip(descs, qtys, rates)
            if d.strip()
        ]
        db.update_document(doc_id, {
            "client_name":      request.form.get("client_name", ""),
            "client_email":     request.form.get("client_email", ""),
            "date":             request.form.get("date", ""),
            "due_date":         request.form.get("due_date", ""),
            "project_overview": request.form.get("project_overview", ""),
            "payment_terms":    request.form.get("payment_terms", ""),
            "tax_rate":         request.form.get("tax_rate", "0"),
            "notes":            request.form.get("notes", ""),
            "status":           doc["status"],
            "line_items":       line_items,
        })
        doc, items = db.get_document(doc_id)
        flash("Saved!", "success")

    subtotal, tax, total = db.calc_totals(items, doc["tax_rate"])
    client_url = url_for("client_view", token=doc["token"], _external=True)
    return render_template("inv_editor.html",
                           settings=s, doc=doc, items=items,
                           subtotal=subtotal, tax=tax, total=total,
                           client_url=client_url)


# ── send ──────────────────────────────────────────────────────────────────────

@app.route("/invoices/send/<doc_id>", methods=["POST"])
@login_required
def inv_send(doc_id):
    doc, items = db.get_document(doc_id)
    if not doc:
        abort(404)
    if doc["status"] == "draft":
        db.update_document(doc_id, {
            **{k: doc[k] for k in
               ("client_name","client_email","date","due_date",
                "project_overview","payment_terms","notes")},
            "tax_rate": doc["tax_rate"],
            "status": "sent",
            "line_items": [{"description": i["description"],
                            "qty": i["qty"], "rate": i["rate"]} for i in items],
        })
    client_url = url_for("client_view", token=doc["token"], _external=True)
    flash(f"Client link ready — copy and share: {client_url}", "info")
    return redirect(url_for("inv_edit", doc_id=doc_id))


# ── delete ────────────────────────────────────────────────────────────────────

@app.route("/invoices/delete/<doc_id>", methods=["POST"])
@login_required
def inv_delete(doc_id):
    doc, _ = db.get_document(doc_id)
    if not doc:
        abort(404)
    db.delete_document(doc_id)
    return redirect(url_for("inv_dashboard", tab=doc["doc_type"] + "s"))


# ── print / PDF ───────────────────────────────────────────────────────────────

@app.route("/invoices/print/<doc_id>")
@login_required
def inv_print(doc_id):
    doc, items = db.get_document(doc_id)
    if not doc:
        abort(404)
    s = db.get_settings()
    subtotal, tax, total = db.calc_totals(items, doc["tax_rate"])
    return render_template("inv_print.html",
                           settings=s, doc=doc, items=items,
                           subtotal=subtotal, tax=tax, total=total)


# ── settings ──────────────────────────────────────────────────────────────────

@app.route("/invoices/settings", methods=["GET", "POST"])
@login_required
def inv_settings():
    s = db.get_settings()
    if request.method == "POST":
        for key in ["business_name","business_email","business_phone",
                    "business_address","logo_url","primary_color",
                    "payment_instructions",
                    "stripe_pk","stripe_sk","stripe_webhook"]:
            val = request.form.get(key)
            if val is not None:
                db.save_setting(key, val)
        new_pw = request.form.get("admin_password", "").strip()
        if new_pw:
            db.save_setting("admin_password", new_pw)
        flash("Settings saved!", "success")
        s = db.get_settings()
    return render_template("inv_settings.html", settings=s)


# ── client view ───────────────────────────────────────────────────────────────

@app.route("/pay/<token>")
def client_view(token):
    doc, items = db.get_by_token(token)
    if not doc:
        abort(404)
    s = db.get_settings()
    subtotal, tax, total = db.calc_totals(items, doc["tax_rate"])
    pk = os.getenv("STRIPE_PK", s.get("stripe_pk", ""))
    return render_template("inv_client.html",
                           doc=doc, items=items, settings=s,
                           subtotal=subtotal, tax=tax, total=total,
                           stripe_pk=pk)


@app.route("/pay/<token>/checkout", methods=["POST"])
def create_checkout(token):
    doc, items = db.get_by_token(token)
    if not doc:
        abort(404)

    sk = _stripe_key()
    if not sk:
        flash("Stripe is not configured yet.", "error")
        return redirect(url_for("client_view", token=token))

    stripe.api_key = sk
    _, _, total = db.calc_totals(items, doc["tax_rate"])

    try:
        chk = stripe.checkout.Session.create(
            payment_method_types=["card"],
            line_items=[{
                "price_data": {
                    "currency": "usd",
                    "product_data": {
                        "name": f"Invoice {doc['number']} – {doc['client_name'] or 'Client'}"
                    },
                    "unit_amount": int(total * 100),
                },
                "quantity": 1,
            }],
            mode="payment",
            success_url=url_for("payment_success", token=token, _external=True)
                         + "?session_id={CHECKOUT_SESSION_ID}",
            cancel_url=url_for("client_view", token=token, _external=True),
            customer_email=doc["client_email"] or None,
        )
        return redirect(chk.url, 303)
    except stripe.error.StripeError as e:
        return f"<h3>Stripe error: {e.user_message}</h3>", 400


@app.route("/pay/<token>/success")
def payment_success(token):
    doc, items = db.get_by_token(token)
    if not doc:
        abort(404)
    db.mark_paid(doc["id"], request.args.get("session_id", ""))
    s = db.get_settings()
    subtotal, tax, total = db.calc_totals(items, doc["tax_rate"])
    return render_template("inv_client.html",
                           doc={**doc, "status": "paid"}, items=items,
                           settings=s, subtotal=subtotal, tax=tax, total=total,
                           paid=True, stripe_pk="")


@app.route("/pay/<token>/approve", methods=["POST"])
def approve_proposal(token):
    doc, items = db.get_by_token(token)
    if not doc or doc["doc_type"] != "proposal":
        abort(404)
    new_id = db.mark_approved(doc["id"])
    s = db.get_settings()
    subtotal, tax, total = db.calc_totals(items, doc["tax_rate"])
    return render_template("inv_client.html",
                           doc={**doc, "status": "approved"}, items=items,
                           settings=s, subtotal=subtotal, tax=tax, total=total,
                           approved=True, stripe_pk="")


# ── stripe webhook ────────────────────────────────────────────────────────────

@app.route("/stripe/webhook", methods=["POST"])
def stripe_webhook():
    s = db.get_settings()
    secret = os.getenv("STRIPE_WEBHOOK", s.get("stripe_webhook", ""))
    payload = request.get_data()
    sig = request.headers.get("Stripe-Signature", "")
    try:
        event = stripe.Webhook.construct_event(payload, sig, secret)
    except (ValueError, stripe.error.SignatureVerificationError):
        return "", 400

    if event["type"] == "checkout.session.completed":
        # success redirect already handles this; webhook is belt-and-suspenders
        pass

    return "", 200


if __name__ == "__main__":
    app.run(debug=True, port=5001)
