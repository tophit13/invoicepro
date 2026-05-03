import json
import os
import sys

print("\n" + "="*40)
print("  Customer Support Bot — Client Setup")
print("="*40 + "\n")

business_name  = input("Business name:              ").strip() or "AcmeCo"
primary_color  = input("Brand color (hex #rrggbb):  ").strip() or "#2563eb"
logo_url       = input("Logo URL (blank to skip):   ").strip()
welcome_msg    = input("Welcome message:            ").strip() or f"Hi! I'm the {business_name} support assistant. How can I help?"
admin_password = input("Admin panel password:       ").strip() or "admin123"
api_key        = input("DeepSeek API key:           ").strip()

system_prompt = (
    f"You are a friendly and professional customer support agent for {business_name}.\n\n"
    "Your job is to:\n"
    "- Answer questions about products, services, pricing, and policies\n"
    "- Help customers with orders, returns, and complaints\n"
    "- Be empathetic, clear, and concise\n"
    "- If you don't know something, say so honestly and offer to escalate to a human agent\n\n"
    "Always be polite and end by asking if there's anything else you can help with."
)

config = {
    "business_name":   business_name,
    "primary_color":   primary_color,
    "logo_url":        logo_url,
    "welcome_message": welcome_msg,
    "admin_password":  admin_password,
    "system_prompt":   system_prompt,
}

with open("config.json", "w") as f:
    json.dump(config, f, indent=2)

with open(".env", "w") as f:
    f.write(f"DEEPSEEK_API_KEY={api_key}\n")
    f.write("SECRET_KEY=change-this-to-something-random\n")

print("\n✓ config.json created")
print("✓ .env created")
print("\nInstalling dependencies...")
os.system(f'"{sys.executable}" -m pip install -r requirements.txt')
print("\n✓ All done!")
print(f"\n  Chat UI  → http://localhost:5000")
print(f"  Admin    → http://localhost:5000/admin")
print(f"\nRun with:  python app.py\n")
