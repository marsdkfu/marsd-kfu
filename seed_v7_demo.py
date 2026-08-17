import os, sqlite3
from datetime import datetime, timedelta
from init_db import DB, h
# init_db.py executes database initialization when imported.
con=sqlite3.connect(DB); con.row_factory=sqlite3.Row
cur=con.cursor()
now=datetime.now()

# Extra departments for a realistic cross-department pilot.
for d in ["الإدارة العامة للموارد البشرية","الإدارة المالية","إدارة الخدمات","إدارة تقنية المعلومات","إدارة التطوير والجودة","إدارة المرافق"]:
    cur.execute("INSERT OR IGNORE INTO departments(name) VALUES(?)",(d,))
dept={r["name"]:r["id"] for r in cur.execute("SELECT * FROM departments")}

# Multiple accounts / roles.
users=[
 ("عيسى البراهيم","essa","123456","مدير النظام","الإدارة العامة للموارد البشرية"),
 ("مدير نظام مساعد","admin2","123456","مدير النظام","الإدارة العامة للموارد البشرية"),
 ("مسؤول الموارد البشرية","hr","123456","الموارد البشرية","الإدارة العامة للموارد البشرية"),
 ("محلل الموارد البشرية","analyst","123456","محلل","الإدارة العامة للموارد البشرية")
]
for name,username,pw,role,d in users:
    cur.execute("""INSERT OR IGNORE INTO users(name,username,password_hash,role,department_id)
                   VALUES(?,?,?,?,?)""",(name,username,h(pw),role,dept[d]))

employees=[
 ("E001","أحمد السالم","الإدارة المالية","ذكر","سعودي","1985-03-15","مدير","مدير قسم"),
 ("E002","محمد العتيبي","الإدارة المالية","ذكر","سعودي","1992-09-22","موظف","محاسب"),
 ("E003","خالد القحطاني","إدارة الخدمات","ذكر","سعودي","1989-01-10","موظف","أخصائي خدمات"),
 ("E004","سارة الدوسري","إدارة الخدمات","أنثى","سعودية","1995-06-08","موظف","أخصائي"),
 ("E005","نورة الحربي","إدارة تقنية المعلومات","أنثى","سعودية","1990-11-17","مدير","مدير قسم"),
 ("E006","عبدالله الشهري","إدارة تقنية المعلومات","ذكر","سعودي","1997-04-02","موظف","مطور نظم"),
 ("E007","ريم الغامدي","إدارة التطوير والجودة","أنثى","سعودية","1993-08-25","موظف","أخصائي جودة"),
 ("E008","يوسف الزهراني","إدارة التطوير والجودة","ذكر","سعودي","1987-12-11","موظف","أخصائي تطوير"),
 ("E009","فاطمة العمري","الإدارة العامة للموارد البشرية","أنثى","سعودية","1991-02-19","موظف","أخصائي موارد بشرية"),
 ("E010","علي المطيري","الإدارة العامة للموارد البشرية","ذكر","سعودي","1983-07-03","مدير","مدير قسم"),
 ("E011","مريم حسن","إدارة المرافق","أنثى","مصرية","1988-05-14","موظف","مهندس"),
 ("E012","حسين علي","إدارة المرافق","ذكر","أردني","1994-10-30","موظف","فني")
]
for no,name,d,gender,nat,birth,cat,title in employees:
    cur.execute("""INSERT INTO employees(emp_no,name,department_id,gender,nationality,birth_date,job_category,job_title)
                   VALUES(?,?,?,?,?,?,?,?)
                   ON CONFLICT(emp_no) DO UPDATE SET name=excluded.name,department_id=excluded.department_id,gender=excluded.gender,
                   nationality=excluded.nationality,birth_date=excluded.birth_date,job_category=excluded.job_category,job_title=excluded.job_title""",
                (no,name,dept[d],gender,nat,birth,cat,title))
emp={r["emp_no"]:r["id"] for r in cur.execute("SELECT id,emp_no FROM employees")}
admin=cur.execute("SELECT id FROM users WHERE username='essa'").fetchone()["id"]
probs={r["name"]:r["id"] for r in cur.execute("SELECT * FROM problems")}
poscats={r["name"]:r["id"] for r in cur.execute("SELECT * FROM positive_categories")}

# Clear only demo-linked operational data, leaving master classifications intact.
cur.execute("DELETE FROM decision_scenarios")
cur.execute("DELETE FROM positive_records")
cur.execute("DELETE FROM observations")
cur.execute("DELETE FROM case_solutions")
cur.execute("DELETE FROM cases")
cur.execute("DELETE FROM decisions")

obs=[
 ("E001","تحسين سرعة إقفال التقارير","اقترح آلية خفضت زمن إقفال التقارير الشهرية.","ميزة","تحسين الإجراءات","مرتفع","معتمد للتعميم",55),
 ("E002","تأخر متكرر في بداية الدوام","رصد تأخر في بداية الدوام خلال عدة أيام.","مشكلة",None,None,None,50),
 ("E003","تميز في خدمة المستفيد","حصل على إشادات متكررة من المستفيدين.","ميزة","خدمة المستفيد","مرتفع","موصى بالتعميم",43),
 ("E004","ضعف التواصل الداخلي","تأخر تمرير معلومات تشغيلية للفريق.","مشكلة",None,None,None,38),
 ("E005","مبادرة أتمتة الطلبات","قاد مبادرة لتقليل المعالجة اليدوية.","ميزة","الابتكار","مرتفع","معتمد للتعميم",32),
 ("E006","جودة إنجاز مرتفعة","إنجاز المهام التقنية بجودة وسرعة.","ميزة","جودة الأداء","متوسط","قيد الدراسة",25),
 ("E007","نقل المعرفة للفريق","نفذت جلسات داخلية لنقل المعرفة.","ميزة","نقل المعرفة","متوسط","موصى بالتعميم",20),
 ("E008","انخفاض بعض المخرجات","انخفاض في المخرجات مقارنة بالمستهدف.","مشكلة",None,None,None,18),
 ("E009","تعاون بين الإدارات","ساهمت في تنسيق مبادرة مشتركة بين الإدارات.","ميزة","التعاون والعمل الجماعي","مرتفع","موصى بالتعميم",12),
 ("E010","ملاحظة قيادية تحتاج مراجعة","ملاحظة تجريبية لم يتم تصنيفها بعد.",None,None,None,None,5),
 ("E011","تحسين استهلاك الموارد","اقترحت إجراءً لتقليل الهدر التشغيلي.","ميزة","تحقيق وفر مالي","مرتفع","قيد الدراسة",9),
 ("E012","تأخر في تنفيذ مهمة","تأخر إنجاز مهمة تشغيلية عن الموعد.","مشكلة",None,None,None,7)
]
for no,title,desc,rtype,cat,impact,gen,days in obs:
    created=(now-timedelta(days=days)).isoformat(timespec="seconds")
    status="مصنفة" if rtype else "غير مصنفة"
    cur.execute("""INSERT INTO observations(target_type,employee_id,department_id,title,description,source,observed_at,
      created_by,created_at,classification_status,record_type,classified_by,classified_at,classification_note)
      VALUES('موظف',?,?,?,?,?,?,?,?,?,?,?,?,?)""",
      (emp[no],None,title,desc,"بيانات تجريبية",created[:10],admin,created,status,rtype,admin if rtype else None,created if rtype else None,"تصنيف تجريبي" if rtype else None))
    oid=cur.lastrowid
    if rtype=="ميزة":
        cur.execute("""INSERT INTO positive_records(observation_id,category_id,impact_level,evidence,recognition_action,generalization_status,sustainability_note,created_at)
          VALUES(?,?,?,?,?,?,?,?)""",(oid,poscats.get(cat),impact,"دليل تجريبي","إشادة وتوثيق",gen,"متابعة استدامة الأثر",created))

# Problem cases linked to the problem observations.
case_specs=[
 ("E002","عدم الالتزام بأوقات العمل","عالية","قيد المعالجة",50,-3),
 ("E004","ضعف التواصل الداخلي","متوسطة","جديدة",38,7),
 ("E008","ضعف الإنتاجية","عالية","قيد المعالجة",18,10),
 ("E012","ضعف الإنتاجية","متوسطة","جديدة",7,14)
]
case_ids=[]
for no,pname,priority,status,days,due_delta in case_specs:
    created=(now-timedelta(days=days)).isoformat(timespec="seconds")
    due=(now+timedelta(days=due_delta)).date().isoformat()
    cur.execute("""INSERT INTO cases(target_type,employee_id,department_id,problem_id,priority,status,description,due_date,created_by,created_at)
      VALUES('موظف',?,?,?,?,?,?,?,?,?)""",(emp[no],None,probs[pname],priority,status,f"حالة تجريبية مرتبطة بـ {pname}",due,admin,created))
    case_ids.append(cur.lastrowid)

sols={r["name"]:r["id"] for r in cur.execute("SELECT * FROM solutions")}
if case_ids and "تقارير دورية للحضور" in sols:
    cur.execute("""INSERT INTO case_solutions(case_id,solution_id,before_value,target_value,after_value,status,created_at)
                   VALUES(?,?,?,?,?,?,?)""",(case_ids[0],sols["تقارير دورية للحضور"],72,90,84,"قيد القياس",now.isoformat(timespec="seconds")))
if len(case_ids)>2 and "حوافز مرتبطة بالأداء" in sols:
    cur.execute("""INSERT INTO case_solutions(case_id,solution_id,before_value,target_value,after_value,status,created_at)
                   VALUES(?,?,?,?,?,?,?)""",(case_ids[2],sols["حوافز مرتبطة بالأداء"],60,85,74,"قيد القياس",now.isoformat(timespec="seconds")))

# Decision + what-if scenarios.
cur.execute("""INSERT INTO decisions(case_id,title,rationale,scope_type,department_id,problem_id,description,owner,
 baseline_value,target_value,after_value,metric_name,estimated_cost,actual_cost,start_date,review_date,status,created_by,created_at)
 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
 (case_ids[0],"رفع الالتزام بأوقات العمل","ارتفاع حالات التأخر","إدارة",dept["الإدارة المالية"],probs["عدم الالتزام بأوقات العمل"],
 "تطبيق حزمة متابعة وتحفيز","الموارد البشرية",72,90,84,"نسبة الالتزام",5000,3200,(now-timedelta(days=30)).date().isoformat(),
 (now+timedelta(days=15)).date().isoformat(),"قيد المتابعة",admin,now.isoformat(timespec="seconds")))
decision_id=cur.lastrowid
for sc in [
 ("تقارير حضور أسبوعية","رقابي",1500,12,30,"منخفض","متابعة أسبوعية"),
 ("برنامج تحفيز وانضباط","تحفيزي",5000,20,45,"متوسط","ربط التحفيز بمؤشرات الالتزام"),
 ("توعية فقط","توعوي",800,6,30,"منخفض","رسائل ولقاءات توعوية")
]:
    cur.execute("""INSERT INTO decision_scenarios(decision_id,name,intervention_type,estimated_cost,expected_impact,expected_days,risk_level,notes)
                   VALUES(?,?,?,?,?,?,?,?)""",(decision_id,*sc))

con.commit(); con.close()
print("V7 demo data seeded:", DB)
