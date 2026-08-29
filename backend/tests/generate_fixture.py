"""Generator for synthetic messy dataset for testing data cleaning pipeline."""

import random
from pathlib import Path
import pandas as pd
import numpy as np


def generate_messy_dataset(n_rows: int = 2000, seed: int = 42) -> pd.DataFrame:
    """Generate ~2000 rows of deliberately messy data matching Section 6 requirements."""
    random.seed(seed)
    np.random.seed(seed)

    first_names = ["John", "Jon", "Jane", "Alice", "Bob", "Charlie", "David", "Emma", "Michael", "Sarah", "Emily", "Robert", "James", "Jessica"]
    last_names = ["Smith", "Smyth", "Johnson", "Williams", "Brown", "Jones", "Miller", "Davis", "Wilson", "Taylor", "Clark", "Hall"]
    cities_clean = ["New York", "San Francisco", "Chicago", "Austin", "Seattle", "Boston", "Denver"]
    
    rows = []
    
    for i in range(n_rows - 20):  # Reserve space for duplicates
        fn = random.choice(first_names)
        ln = random.choice(last_names)
        name = f"{fn} {ln}"
        
        # City variants
        base_city = random.choice(cities_clean)
        if base_city == "New York":
            city = random.choice([
                "New York", "new york ", "NEW-YORK", " New York", "new york", "New York  "
            ])
        elif base_city == "San Francisco":
            city = random.choice([
                "San Francisco", "san francisco ", "SAN-FRANCISCO", "san francisco"
            ])
        else:
            city = random.choice([
                base_city, base_city.lower(), f" {base_city} ", base_city.upper()
            ])
            
        # Age
        if random.random() < 0.01:
            age = random.choice([-3, 250, -10, 180])
        elif random.random() < 0.05:
            age = np.nan
        else:
            age = random.randint(22, 68)
            
        # Salary (numeric with currency symbols, commas, blanks, N/A)
        if random.random() < 0.05:
            salary = random.choice(["N/A", "", "nan", "None", np.nan])
        else:
            base_sal = random.randint(45, 160) * 1000
            salary_fmt = random.choice([
                f"${base_sal:,}",
                f"{base_sal:,}",
                f"{base_sal}",
                f"${base_sal} ",
                f" ${base_sal:,} "
            ])
            salary = salary_fmt
            
        # Date column (mixed formats)
        year = random.randint(2020, 2024)
        month = random.randint(1, 12)
        day = random.randint(1, 28)
        date_fmt = random.choice([
            f"{year:04d}-{month:02d}-{day:02d}",
            f"{day:02d}/{month:02d}/{year:04d}",
            f"{month:02d}/{day:02d}/{year:04d}",
            f"Jan {day:02d} {year:04d}" if month == 1 else f"Mar {day:02d} {year:04d}" if month == 3 else f"{year:04d}/{month:02d}/{day:02d}"
        ])
        
        # Email
        clean_email = f"{fn.lower()}.{ln.lower()}{random.randint(1, 99)}@example.com"
        if random.random() < 0.03:
            # Invalid email
            email = random.choice(["not_an_email", "bad@@domain.com", f"{fn.lower()}@", "plainaddress", "missingdot@domain"])
        elif random.random() < 0.15:
            # Dirty casing/whitespace
            email = random.choice([
                f" {clean_email} ",
                clean_email.upper(),
                f"{clean_email}  "
            ])
        else:
            email = clean_email
            
        # Phone
        phone_digits = "".join([str(random.randint(0, 9)) for _ in range(10)])
        if random.random() < 0.05:
            phone = "123"  # Invalid (<7 digits)
        elif random.random() < 0.3:
            phone = f"+1 ({phone_digits[:3]}) {phone_digits[3:6]}-{phone_digits[6:]}"
        elif random.random() < 0.3:
            phone = f"{phone_digits[:3]}-{phone_digits[3:6]}-{phone_digits[6:]}"
        else:
            phone = phone_digits
            
        # Boolean column (is_subscribed)
        is_sub = random.choice(["yes", "no", "y", "n", "true", "false", "1", "0", "True", "False", "Y", "N"])
        
        # 60% empty column (referral_notes)
        if random.random() < 0.60:
            referral_notes = np.nan
        else:
            referral_notes = random.choice(["promo_2024", "friend_ref", "campaign_a", "partner"])
            
        rows.append({
            "name": name,
            "age": age,
            "salary": salary,
            "join_date": date_fmt,
            "city": city,
            "email": email,
            "phone": phone,
            "is_subscribed": is_sub,
            "referral_notes": referral_notes
        })
        
    # Inject 3+ extreme salary outliers
    outlier_indices = [20, 100, 200, 300, 500]
    for idx in outlier_indices:
        if idx < len(rows):
            rows[idx]["salary"] = "$50,000,000"
            rows[idx]["email"] = f"outlier_{idx}@example.com"
            rows[idx]["phone"] = "5551234567"

    df = pd.DataFrame(rows)
    
    # Inject 5 exact duplicate rows
    dupes = df.iloc[10:15].copy()
    
    # Inject 10 fuzzy duplicate people (e.g. "Jon Smith" vs "John Smith", same email)
    fuzzy_dupes = []
    for i in range(10):
        src_row = df.iloc[30 + i].to_dict()
        src_row["name"] = src_row["name"].replace("John", "Jon").replace("Smyth", "Smith")
        # Keep same email and phone
        fuzzy_dupes.append(src_row)
        
    df = pd.concat([df, dupes, pd.DataFrame(fuzzy_dupes)], ignore_index=True)
    return df


if __name__ == "__main__":
    out_path = Path(__file__).parent / "fixtures" / "messy_data.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df = generate_messy_dataset(2000)
    df.to_csv(out_path, index=False)
    print(f"Generated {len(df)} rows to {out_path}")
