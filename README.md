# Fresher Job Finder (India + Foreign) 🚀
![Flask](https://img.shields.io/badge/Flask-3.x-black)
![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![Free APIs](https://img.shields.io/badge/APIs-Free%20Only-success)
![License](https://img.shields.io/badge/License-MIT-green)

An **Indeed-like job finder** for **Freshers + Interns** with:
- ✅ **Daily homepage feed (10–15 jobs)** without searching
- ✅ India / Foreign tabs + country dropdown
- ✅ Search + filters + sort (Newest)
- ✅ Visa sponsorship indicator for foreign jobs (heuristic)
- ✅ Bookmarks + Search History + Saved Searches
- ✅ Dark/Light toggle (stored in localStorage)

> No paid APIs. Uses only public endpoints + RSS + ATS public boards.

---

## ✨ Live Demo
- Add your deployed link here after deployment:
  - **Render:** `<your-url>`
  - **Fly.io:** `<your-url>`

---

## 📸 Screenshots
Add screenshots in `/assets` and update paths below:
- Home (Daily Feed)  
  `assets/home.png`
- Search Results  
  `assets/search.png`
- Bookmarks + Saved Searches  
  `assets/bookmarks.png`

---

## ✅ Features
### Homepage (Daily Feed)
- Shows jobs instantly (like Indeed homepage)
- **Does NOT apply fresher/intern filters on homepage** (so feed never looks empty)

### Search Mode
- Search by title + (optional) location (“Jobs near you”)
- Filters:
  - Remote only
  - Fresher/Entry only
  - Internship only
  - Visa sponsorship only (Foreign)

### UX
- Search History (last 20)
- Saved Searches (pin searches)
- Bookmarks (save jobs)
- Dark/Light theme toggle

---

## 🧠 Data Sources (Free/Safe)
- **Remotive API** (public)
- **Arbeitnow API** (public)
- **RSS boards** (RemoteOK, WeWorkRemotely, + any RSS you add)
- **ATS public boards** (configurable):
  - Greenhouse
  - Lever
  - SmartRecruiters
- **Google Alerts RSS** (your own feeds)
- **USAJOBS** (public endpoint, optional)

> ⚠️ We do **NOT** scrape Indeed/Glassdoor (ToS restrictions).

---

## 📂 Project Structure
```txt
.
├─ app.py
├─ requirements.txt
├─ Procfile
├─ templates/
│  └─ index.html
└─ assets/ (optional screenshots)