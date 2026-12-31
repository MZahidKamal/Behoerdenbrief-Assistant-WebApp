"""The text of `README.txt` in every data export (PRD H-06, MEMORY D-371)."""

from datetime import date
from typing import Final

# Both texts say the same. Change them together.
_README_TEXT: Final = """\
YOUR DATA FROM BEHÖRDENBRIEF ASSISTANT
Created on: {created_on}
Number of ZIP files (parts): {part_count}

If there is more than one part, please download all of them.

What is inside:
- account.json: your profile, your address and your settings
- cases.json: your cases with their numbers and contacts
- transactions.json: the list of your transactions
- billing.json: your subscription and your invoices
- letters: one folder for each letter, with the original pages, the text, the
  explanation, the translation, the reply and its PDF files

You can open the JSON files with any text editor. If a page has not passed the
malware scan, its file is left out. The file letter.json of this letter says so.

Please keep these files safe. After the download, the app does not protect them
any more. Everyone who can open them can read your letters.


Behördenbrief Assistant থেকে আপনার তথ্য
তৈরির তারিখ: {created_on}
ZIP ফাইলের সংখ্যা (অংশ): {part_count}

একটির বেশি অংশ থাকলে দয়া করে সবগুলো ডাউনলোড করুন।

ভেতরে যা আছে:
- account.json: আপনার প্রোফাইল, ঠিকানা ও সেটিংস
- cases.json: অফিসে আপনার চলমান বিষয়গুলো (Vorgang), সেগুলোর নম্বর ও যোগাযোগের তথ্য
- transactions.json: আপনার চিঠির কাজের তালিকা
- billing.json: আপনার সাবস্ক্রিপশন ও ইনভয়েস
- letters: প্রতিটি চিঠির জন্য একটি করে ফোল্ডার। এতে আছে মূল পৃষ্ঠা, চিঠির লেখা,
  ব্যাখ্যা, অনুবাদ, উত্তর এবং উত্তরের PDF ফাইল

JSON ফাইলগুলো যেকোনো টেক্সট এডিটর দিয়ে খোলা যায়। কোনো পৃষ্ঠা ম্যালওয়্যার স্ক্যানে
উত্তীর্ণ না হলে তার ফাইল এখানে থাকে না। ওই চিঠির letter.json ফাইলে তা লেখা থাকে।

ফাইলগুলো নিরাপদে রাখুন। ডাউনলোডের পর অ্যাপ এগুলোকে আর সুরক্ষা দেয় না।
যিনি ফাইলগুলো খুলতে পারবেন, তিনি আপনার চিঠিও পড়তে পারবেন।
"""


def build_readme(*, created_on: date, part_count: int) -> bytes:
    """Build the text in English and Bengali.

    Args:
        created_on: The day of the export in Berlin.
        part_count: The number of ZIP files of the export.

    Returns:
        The file in UTF-8.
    """
    text = _README_TEXT.format(created_on=created_on.isoformat(), part_count=part_count)
    # The line ends of Windows, so every simple text editor shows the lines.
    return text.replace("\n", "\r\n").encode()
