# YouTube Speed MP3 (Chrome Extension)

Chrome Extension สำหรับแปลงคลิป YouTube เป็นไฟล์ **MP3** พร้อมปรับตัวคูณความเร็วได้ในตัว (`x0.5`, `x1`, `x2`, `x2.85`, `x3`, `x4`, `x5`, `x6` หรือกรอกความเร็วเอง `0.25x – 8x`)

---

## วิธีติดตั้ง (ทำครั้งเดียว — รันซ่อนเบื้องหลังอัตโนมัติตอนบูต Windows)

### 1. ตั้งค่าให้ Server รันซ่อนอัตโนมัติ
ดับเบิลคลิกไฟล์:
`server/install_autostart.bat`

สคริปต์นี้จะ:
- สร้าง Shortcut ในโฟลเดอร์ Windows Startup (`shell:startup`) ชี้ไปที่ `server/start_server_hidden.vbs`
- เปิด Server แบบซ่อนหน้าต่างให้ใช้งานได้ทันทีโดยไม่ต้องรีบูตเครื่อง

*(หากต้องการปิดและลบออกจาก Startup ในอนาคต ให้ดับเบิลคลิก `server/uninstall_autostart.bat`)*

### 2. ติดตั้ง Extension ใน Chrome
1. เปิด Chrome แล้วไปที่ `chrome://extensions/`
2. เปิด **Developer mode** (มุมขวาบน)
3. กด **Load unpacked** แล้วเลือกโฟลเดอร์:
   `C:\Users\WINDOWS\.gemini\antigravity\scratch\yt-speed-mp3-extension\extension`
4. (ถ้าเคยโหลดไว้แล้ว ให้กดปุ่ม **Reload ↻** บนการ์ด Extension)

---

## วิธีใช้งาน
1. เปิดคลิป YouTube ที่ต้องการใน Chrome
2. กดไอคอน **YT Speed MP3** บนแถบ Extension (มุมขวาบนจะขึ้นสีเขียวว่า **Server Online**)
3. กดเลือกตัวคูณความเร็ว เช่น **x3** หรือ **x2.85**
   - **Preserve pitch** (เปิดไว้เป็นค่าเริ่มต้น): เสียงพูดจะชัดเป็นธรรมชาติ ไม่แหลมเหมือนชิปมังก์
4. กด **Convert and Download (x3)** — เมื่อแปลงเสร็จ Chrome จะดาวน์โหลดไฟล์ `.mp3` ให้อัตโนมัติทันที (ปิดหน้าต่าง Popup ระหว่างรอได้)
