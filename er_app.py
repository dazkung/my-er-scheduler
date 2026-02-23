import streamlit as st
import pandas as pd
from ortools.sat.python import cp_model
import holidays
from datetime import date
import io
import hashlib

def get_color_from_name(name):
    h = hashlib.md5(name.encode()).hexdigest()
    return f"background-color: #{h[:6]}44"

st.set_page_config(page_title="ER Scheduler Pro v3.6", layout="wide")

st.title("🏥 ER Doctor Scheduler (Simplified Holiday Logic)")
st.caption("🚀 Priority: Strict Global Balance > Equal Holiday/Night Shifts | **by Chanipat Meelarp**")

# --- 1. Session State ---
if 'leave_data' not in st.session_state:
    st.session_state.leave_data = []

# --- 2. Sidebar ---
with st.sidebar:
    st.header("⚙️ ตั้งค่าหลัก")
    year = st.number_input("ปี (ค.ศ.)", value=2026)
    month = st.number_input("เดือน (1-12)", min_value=1, max_value=12, value=4)
    doctor_names = st.text_area("รายชื่อแพทย์", value="Dr.A, Dr.B, Dr.C, Dr.D, Dr.E, Dr.F")
    doctors = [d.strip() for d in doctor_names.split(",") if d.strip()]
    enable_night = st.checkbox("จัดเวรดึกด้วย", value=True)
    max_streak_val = st.slider("อยู่เวรติดกันได้ไม่เกิน (วัน)", 1, 7, 5)
    st.divider()
    max_off_limit = st.number_input("จำกัดเวรนอกเวลาสูงสุดต่อคน", value=15)
    st.info("Developed by Chanipat Meelarp")

# --- 3. Leave Request ---
st.subheader("📅 รายการลา (Leave Request)")
with st.expander("เพิ่มรายการลา", expanded=False):
    c1, c2, c3 = st.columns(3)
    with c1: sel_dr = st.selectbox("แพทย์", doctors, key="dr")
    with c2: sel_day = st.number_input("วันที่", min_value=1, max_value=31, value=1, key="day")
    with c3: sel_shifts = st.multiselect("กะ", ["เช้า", "บ่าย", "ดึก"] if enable_night else ["เช้า", "บ่าย"], key="sh")
    if st.button("➕ บันทึก"):
        if sel_shifts:
            st.session_state.leave_data.append({"ชื่อ": sel_dr, "วันที่": sel_day, "indices": [0 if s == "เช้า" else 1 if s == "บ่าย" else 2 for s in sel_shifts], "label": ", ".join(sel_shifts)})
            st.rerun()

if st.session_state.leave_data:
    df_l = pd.DataFrame([{"ชื่อ": l["ชื่อ"], "วันที่": l["วันที่"], "กะ": l["label"]} for l in st.session_state.leave_data])
    st.table(df_l)
    if st.button("🗑️ ล้างข้อมูลการลา"):
        st.session_state.leave_data = []
        st.rerun()

st.divider()

# --- 4. Shift Needs ---
col1, col2 = st.columns(2)
with col1:
    st.subheader("👥 จำนวนคนต่อเวร")
    needs = {
        "OFFICIAL": st.slider("เช้า (วันธรรมดา)", 1, 5, (1, 2)),
        "HOLIDAY_MORNING": st.slider("เช้า (วันหยุด)", 1, 5, (2, 2)),
        "AFTERNOON": st.slider("บ่าย (ทุกวัน)", 1, 5, (2, 3)),
        "NIGHT": st.slider("ดึก (ทุกวัน)", 1, 5, (1, 2)) if enable_night else (0, 0)
    }
with col2:
    st.subheader("⚖️ Credit ลดเวร (Priority หลัก)")
    credits = {dr: st.number_input(f"Credit ลดเวร: {dr}", value=0, min_value=0) for dr in doctors}

# --- 5. Calculation Logic ---
th_holidays = holidays.Thailand(years=year)
num_days = (date(year, month % 12 + 1, 1) - date(year, month, 1)).days if month < 12 else 31
days_info = [((date(year, month, d).weekday() >= 5) or (date(year, month, d) in th_holidays)) for d in range(1, num_days+1)]

if st.button("🚀 เริ่มจัดตารางเวร (v3.6 Optimized)", type="primary", use_container_width=True):
    with st.status("⏳ AI กำลังคำนวณเวรให้แฟร์ที่สุด...", expanded=True) as status:
        model = cp_model.CpModel()
        shifts_range = [0, 1, 2] if enable_night else [0, 1]
        x = {(d, s, dr): model.NewBoolVar(f'v_{d}_{s}_{dr}') for d in range(num_days) for s in shifts_range for dr in doctors}
        work = {(d, dr): model.NewBoolVar(f'work_{d}_{dr}') for d in range(num_days) for dr in doctors}
        
        for d in range(num_days):
            for dr in doctors:
                model.AddMaxEquality(work[d, dr], [x[d, s, dr] for s in shifts_range])

        # Hard Constraints
        for d in range(num_days):
            for s in shifts_range:
                # กำหนดจำนวนคน: ถ้ากะเช้าวันหยุด ใช้ค่า HOLIDAY_MORNING
                if s == 0:
                    min_p, max_p = needs["HOLIDAY_MORNING"] if days_info[d] else needs["OFFICIAL"]
                elif s == 1:
                    min_p, max_p = needs["AFTERNOON"]
                else:
                    min_p, max_p = needs["NIGHT"]
                
                model.AddLinearConstraint(sum(x[d, s, dr] for dr in doctors), min_p, max_p)
            
            for dr in doctors:
                model.Add(x[d, 0, dr] + x[d, 1, dr] <= 1)
                if 2 in shifts_range:
                    model.Add(x[d, 1, dr] + x[d, 2, dr] <= 1)
                    if d < num_days - 1: model.Add(x[d, 2, dr] + x[d+1, 0, dr] <= 1)

        for dr in doctors:
            for d in range(num_days - max_streak_val):
                model.Add(sum(work[d + i, dr] for i in range(max_streak_val + 1)) <= max_streak_val)

        for l in st.session_state.leave_data:
            if l['วันที่'] <= num_days:
                for s_idx in l['indices']: model.Add(x[l['วันที่']-1, s_idx, l['ชื่อ']] == 0)

        # --- Objective Function ---
        penalties = []
        
        # 1. ยอดในเวลา (เกลี่ย + Credit)
        total_slots_in = sum(needs["OFFICIAL"][0] for d in range(num_days) if not days_info[d])
        target_in_with_credits = (total_slots_in + sum(credits.values())) // len(doctors)
        
        # 2. ยอดนอกเวลารวม (วันหยุด + บ่าย + ดึก)
        total_slots_off = sum(needs["HOLIDAY_MORNING"][0] if days_info[d] else 0 for d in range(num_days)) + \
                          (num_days * needs["AFTERNOON"][0]) + \
                          (num_days * (needs["NIGHT"][0] if enable_night else 0))
        target_off = total_slots_off // len(doctors)

        # 3. เป้าหมายย่อยเพื่อความแฟร์ (ดึก และ วันหยุด)
        total_night = num_days * (needs["NIGHT"][0] if enable_night else 0)
        target_night = total_night // len(doctors)
        
        # วันหยุด (เช้า/บ่าย ของวันที่เป็นวันหยุด)
        total_hol_slots = sum((needs["HOLIDAY_MORNING"][0] + needs["AFTERNOON"][0]) for d in range(num_days) if days_info[d])
        target_hol = total_hol_slots // len(doctors)

        for dr in doctors:
            # Main Priority: ยอดรวมในเวลา
            in_vars = [x[d, 0, dr] for d in range(num_days) if not days_info[d]]
            diff_in = model.NewIntVar(-50, 50, f'diff_in_{dr}')
            model.Add(diff_in == (sum(in_vars) + credits[dr]) - target_in_with_credits)
            sq_in = model.NewIntVar(0, 2500, f'sq_in_{dr}'); model.AddMultiplicationEquality(sq_in, [diff_in, diff_in])
            penalties.append(sq_in * 10000)

            # Main Priority: ยอดรวมนอกเวลา
            off_vars = [x[d, s, dr] for d in range(num_days) for s in shifts_range if not (s==0 and not days_info[d])]
            diff_off = model.NewIntVar(-50, 50, f'diff_off_{dr}')
            model.Add(diff_off == sum(off_vars) - target_off)
            sq_off = model.NewIntVar(0, 2500, f'sq_off_{dr}'); model.AddMultiplicationEquality(sq_off, [diff_off, diff_off])
            penalties.append(sq_off * 10000)

            # Sub Priority: เกลี่ยวันหยุดให้เท่ากัน
            dr_hol_vars = [x[d, s, dr] for d in range(num_days) if days_info[d] for s in [0, 1]]
            diff_h = model.NewIntVar(-20, 20, f'diff_h_{dr}')
            model.Add(diff_h == sum(dr_hol_vars) - target_hol)
            sq_h = model.NewIntVar(0, 400, f'sq_h_{dr}'); model.AddMultiplicationEquality(sq_h, [diff_h, diff_h])
            penalties.append(sq_h * 50)

            # Sub Priority: เกลี่ยเวรดึกให้เท่ากัน
            if enable_night:
                dr_night_vars = [x[d, 2, dr] for d in range(num_days)]
                diff_n = model.NewIntVar(-20, 20, f'diff_n_{dr}')
                model.Add(diff_n == sum(dr_night_vars) - target_night)
                sq_n = model.NewIntVar(0, 400, f'sq_n_{dr}'); model.AddMultiplicationEquality(sq_n, [diff_n, diff_n])
                penalties.append(sq_n * 50)

            # Anti-Jump
            for d in range(1, num_days - 1):
                is_jump = model.NewBoolVar(f'jump_{dr}_{d}')
                model.Add(is_jump >= (1-work[d-1, dr]) + work[d, dr] + (1-work[d+1, dr]) - 2)
                penalties.append(is_jump * 500)

        model.Minimize(sum(penalties))
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = 60.0
        status_code = solver.Solve(model)
        status.update(label="✅ จัดสำเร็จ!", state="complete", expanded=False)

    if status_code in [cp_model.OPTIMAL, cp_model.FEASIBLE]:
        res = []
        max_slots = {"เช้า": max(needs["OFFICIAL"][1], needs["HOLIDAY_MORNING"][1]), "บ่าย": needs["AFTERNOON"][1], "ดึก": needs["NIGHT"][1]}
        summary = {dr: {"ในเวลา":0, "เวรวันหยุด":0, "เวรดึก":0, "รวมนอกเวลา":0, "รวมทั้งหมด":0} for dr in doctors}

        for d in range(num_days):
            row = {"วันที่": d+1, "ประเภท": "วันหยุด" if days_info[d] else "ปกติ"}
            for s, s_name in enumerate(["เช้า", "บ่าย", "ดึก"]):
                if s not in shifts_range: continue
                on_duty = [dr for dr in doctors if solver.Value(x[d, s, dr]) == 1]
                for i in range(max_slots[s_name]):
                    row[f"{s_name} {i+1}"] = on_duty[i] if i < len(on_duty) else ""
                
                for dr in on_duty:
                    summary[dr]["รวมทั้งหมด"] += 1
                    if s == 0 and not days_info[d]:
                        summary[dr]["ในเวลา"] += 1
                    elif days_info[d] and (s == 0 or s == 1):
                        summary[dr]["เวรวันหยุด"] += 1
                        summary[dr]["รวมนอกเวลา"] += 1
                    elif s == 2:
                        summary[dr]["เวรดึก"] += 1
                        summary[dr]["รวมนอกเวลา"] += 1
                    else: # บ่ายวันธรรมดา
                        summary[dr]["รวมนอกเวลา"] += 1
            res.append(row)
        
        df_res = pd.DataFrame(res)
        df_sum = pd.DataFrame(summary).T.reset_index().rename(columns={'index': 'ชื่อแพทย์'})

        st.subheader("📊 ตารางเวร")
        st.dataframe(df_res.style.applymap(lambda v: get_color_from_name(v) if v in doctors else ("background-color: #FFF9C4" if v=="วันหยุด" else "")), use_container_width=True)
        
        st.subheader("📊 สรุปยอดเวร (เน้นความเท่าเทียม)")
        st.write("- **ในเวลา**: เช้าวันธรรมดา (หักลบตาม Credit แล้ว)\n- **เวรวันหยุด**: เช้าและบ่ายของวันหยุด\n- **รวมนอกเวลา**: วันหยุด + บ่ายธรรมดา + ดึก")
        st.table(df_sum)
        
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
            df_res.to_excel(writer, index=False, sheet_name='ตารางเวร')
            df_sum.to_excel(writer, index=False, sheet_name='สรุปยอดเวร')
        st.download_button("📥 ดาวน์โหลด Excel", buffer.getvalue(), f"ER_Schedule_{month}.xlsx", type="primary")
    else:
        st.error("❌ จัดไม่สำเร็จ กรุณาลองปรับเพิ่มค่า Max Streak")