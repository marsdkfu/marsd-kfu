
import sqlite3, os, hashlib
from datetime import datetime

BASE=os.path.dirname(os.path.abspath(__file__))
DB=os.environ.get("DB_PATH", os.path.join(BASE,"hr_decision.db"))
os.makedirs(os.path.dirname(os.path.abspath(DB)), exist_ok=True)
con=sqlite3.connect(DB)
con.row_factory=sqlite3.Row
cur=con.cursor()
cur.executescript("""
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS departments(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,username TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,
 role TEXT NOT NULL,department_id INTEGER,active INTEGER DEFAULT 1,FOREIGN KEY(department_id) REFERENCES departments(id));
CREATE TABLE IF NOT EXISTS employees(
 id INTEGER PRIMARY KEY AUTOINCREMENT,emp_no TEXT UNIQUE NOT NULL,name TEXT NOT NULL,department_id INTEGER,
 gender TEXT,nationality TEXT,birth_date TEXT,job_category TEXT,job_title TEXT,manager_id INTEGER,FOREIGN KEY(department_id) REFERENCES departments(id));
CREATE TABLE IF NOT EXISTS problems(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT UNIQUE NOT NULL,axis TEXT,description TEXT);
CREATE TABLE IF NOT EXISTS solutions(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT UNIQUE NOT NULL,solution_type TEXT,description TEXT,success_indicator TEXT);
CREATE TABLE IF NOT EXISTS problem_solutions(problem_id INTEGER,solution_id INTEGER,PRIMARY KEY(problem_id,solution_id));
CREATE TABLE IF NOT EXISTS cases(
 id INTEGER PRIMARY KEY AUTOINCREMENT,target_type TEXT NOT NULL,employee_id INTEGER,department_id INTEGER,problem_id INTEGER NOT NULL,
 priority TEXT NOT NULL,status TEXT NOT NULL,description TEXT,due_date TEXT,created_by INTEGER,created_at TEXT,closed_at TEXT,
 reopened_count INTEGER DEFAULT 0,FOREIGN KEY(employee_id) REFERENCES employees(id),FOREIGN KEY(department_id) REFERENCES departments(id),
 FOREIGN KEY(problem_id) REFERENCES problems(id),FOREIGN KEY(created_by) REFERENCES users(id));
CREATE TABLE IF NOT EXISTS root_causes(id INTEGER PRIMARY KEY AUTOINCREMENT,case_id INTEGER,cause_type TEXT,description TEXT,severity INTEGER,created_at TEXT);
CREATE TABLE IF NOT EXISTS case_solutions(
 id INTEGER PRIMARY KEY AUTOINCREMENT,case_id INTEGER,solution_id INTEGER,before_value TEXT,target_value TEXT,after_value TEXT,status TEXT,created_at TEXT);
CREATE TABLE IF NOT EXISTS tasks(
 id INTEGER PRIMARY KEY AUTOINCREMENT,case_id INTEGER,title TEXT,owner_user_id INTEGER,due_date TEXT,priority TEXT,status TEXT,
 created_at TEXT,completed_at TEXT);
CREATE TABLE IF NOT EXISTS decisions(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 case_id INTEGER,
 title TEXT NOT NULL,
 rationale TEXT,
 scope_type TEXT,
 department_id INTEGER,
 problem_id INTEGER,
 description TEXT,
 owner TEXT,
 baseline_value REAL,
 target_value REAL,
 after_value REAL,
 metric_name TEXT,
 estimated_cost REAL DEFAULT 0,
 actual_cost REAL DEFAULT 0,
 start_date TEXT,
 review_date TEXT,
 status TEXT DEFAULT 'مقترح',
 created_by INTEGER,
 created_at TEXT NOT NULL,
 approved_by INTEGER,
 approved_at TEXT
);
CREATE TABLE IF NOT EXISTS case_timeline(id INTEGER PRIMARY KEY AUTOINCREMENT,case_id INTEGER,event TEXT,details TEXT,created_by INTEGER,created_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id INTEGER,action TEXT,entity_type TEXT,entity_id TEXT,details TEXT,created_at TEXT);

CREATE TABLE IF NOT EXISTS decision_scenarios(
 id INTEGER PRIMARY KEY AUTOINCREMENT, decision_id INTEGER NOT NULL,
 name TEXT NOT NULL, intervention_type TEXT, estimated_cost REAL DEFAULT 0,
 expected_impact REAL, expected_days INTEGER, risk_level TEXT, notes TEXT,
 selected INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS knowledge_items(
 id INTEGER PRIMARY KEY AUTOINCREMENT, item_type TEXT NOT NULL,
 title TEXT NOT NULL, problem_id INTEGER, positive_category_id INTEGER,
 description TEXT, outcome TEXT, success_score REAL, department_id INTEGER,
 source_ref TEXT, approved INTEGER DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT,severity TEXT,details TEXT,created_at TEXT);

CREATE TABLE IF NOT EXISTS observations(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 target_type TEXT NOT NULL,
 employee_id INTEGER,
 department_id INTEGER,
 title TEXT NOT NULL,
 description TEXT NOT NULL,
 source TEXT,
 observed_at TEXT,
 created_by INTEGER,
 created_at TEXT NOT NULL,
 classification_status TEXT NOT NULL DEFAULT 'غير مصنفة',
 record_type TEXT,
 classified_by INTEGER,
 classified_at TEXT,
 classification_note TEXT
);
CREATE TABLE IF NOT EXISTS positive_categories(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 name TEXT UNIQUE NOT NULL,
 axis TEXT,
 description TEXT
);

CREATE TABLE IF NOT EXISTS decision_scenarios(
 id INTEGER PRIMARY KEY AUTOINCREMENT, decision_id INTEGER NOT NULL,
 name TEXT NOT NULL, intervention_type TEXT, estimated_cost REAL DEFAULT 0,
 expected_impact REAL, expected_days INTEGER, risk_level TEXT, notes TEXT,
 selected INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS knowledge_items(
 id INTEGER PRIMARY KEY AUTOINCREMENT, item_type TEXT NOT NULL,
 title TEXT NOT NULL, problem_id INTEGER, positive_category_id INTEGER,
 description TEXT, outcome TEXT, success_score REAL, department_id INTEGER,
 source_ref TEXT, approved INTEGER DEFAULT 0, created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS positive_records(
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 observation_id INTEGER UNIQUE NOT NULL,
 category_id INTEGER,
 impact_level TEXT,
 evidence TEXT,
 recognition_action TEXT,
 generalization_status TEXT DEFAULT 'قيد الدراسة',
 sustainability_note TEXT,
 created_at TEXT NOT NULL
);

""")



# v7 decision-support migration for persistent databases
decision_cols={r[1] for r in cur.execute("PRAGMA table_info(decisions)").fetchall()}
decision_additions={
 "scope_type":"TEXT","department_id":"INTEGER","problem_id":"INTEGER","description":"TEXT","owner":"TEXT",
 "baseline_value":"REAL","target_value":"REAL","after_value":"REAL","metric_name":"TEXT",
 "estimated_cost":"REAL DEFAULT 0","actual_cost":"REAL DEFAULT 0","start_date":"TEXT","review_date":"TEXT"
}
for col,ctype in decision_additions.items():
    if col not in decision_cols:
        cur.execute(f"ALTER TABLE decisions ADD COLUMN {col} {ctype}")
con.commit()

# v6 employee demographic/classification migration
employee_cols={r[1] for r in cur.execute("PRAGMA table_info(employees)").fetchall()}
if "nationality" not in employee_cols:
    cur.execute("ALTER TABLE employees ADD COLUMN nationality TEXT")
if "birth_date" not in employee_cols:
    cur.execute("ALTER TABLE employees ADD COLUMN birth_date TEXT")
con.commit()

departments=["الإدارة العامة للموارد البشرية","الإدارة المالية","إدارة الخدمات","إدارة تقنية المعلومات","الإدارة الأكاديمية"]
for d in departments:
    cur.execute("INSERT OR IGNORE INTO departments(name) VALUES(?)",(d,))
con.commit()

def h(p): return hashlib.sha256(p.encode()).hexdigest()
hr_id=cur.execute("SELECT id FROM departments WHERE name='الإدارة العامة للموارد البشرية'").fetchone()[0]
users=[
 ("عيسى البراهيم","essa","123456","مدير النظام",hr_id),
 ("محلل الموارد البشرية","analyst","123456","محلل",hr_id),
 ("مسؤول الموارد البشرية","hr","123456","الموارد البشرية",hr_id),
]
for u in users:
    cur.execute("INSERT OR IGNORE INTO users(name,username,password_hash,role,department_id) VALUES(?,?,?,?,?)",(u[0],u[1],h(u[2]),u[3],u[4]))

problems=[
 ("عدم الالتزام بأوقات العمل","الانضباط الوظيفي","تكرار التأخر أو عدم الالتزام ببداية ونهاية الدوام"),
 ("ضعف الإنتاجية","الأداء والإنتاجية","انخفاض المخرجات مقارنة بالمستهدف"),
 ("ضعف التحفيز","الحوافز والمكافآت","ضعف المبادرة والاندماج"),
 ("ضعف التواصل الداخلي","التواصل","تأخر أو عدم وضوح انتقال المعلومات"),
]
for p in problems:
    cur.execute("INSERT OR IGNORE INTO problems(name,axis,description) VALUES(?,?,?)",p)
solutions=[
 ("بصمة مفاجئة","رقابي","تحقق مفاجئ للحضور وفق الضوابط","ارتفاع الالتزام"),
 ("تقارير دورية للحضور","رقابي","تحليل دوري للحضور والتأخر","انخفاض التأخر"),
 ("حوافز مرتبطة بالأداء","تحفيزي","ربط الحوافز بمؤشرات قابلة للقياس","ارتفاع تحقيق المستهدفات"),
 ("تحديد مستهدفات فردية","تنظيمي","وضع أهداف واضحة ومراجعتها دوريًا","تحسن إنجاز الأهداف"),
]
for s in solutions:
    cur.execute("INSERT OR IGNORE INTO solutions(name,solution_type,description,success_indicator) VALUES(?,?,?,?)",s)


positive_categories=[
 ("القيادة الفاعلة","القيادة","ممارسة قيادية ذات أثر إيجابي"),
 ("المبادرة","التميز الفردي","مبادرة استباقية تحقق قيمة"),
 ("الابتكار","التطوير","فكرة أو ممارسة جديدة تحسن الأداء"),
 ("جودة الأداء","الأداء","تميز في جودة أو دقة أو سرعة الإنجاز"),
 ("التعاون والعمل الجماعي","بيئة العمل","سلوك تعاوني يعزز أداء الفريق"),
 ("خدمة المستفيد","تجربة المستفيد","ممارسة متميزة في خدمة المستفيدين"),
 ("نقل المعرفة","التعلم المؤسسي","مشاركة المعرفة أو تدريب الزملاء"),
 ("تحسين الإجراءات","الكفاءة","مساهمة في تبسيط أو تطوير إجراء"),
 ("تحقيق وفر مالي","الكفاءة المالية","ممارسة تحقق خفض تكلفة أو كفاءة أعلى"),
 ("الانضباط المتميز","الانضباط","نموذج إيجابي في الالتزام والانضباط")
]
for pc in positive_categories:
    cur.execute("INSERT OR IGNORE INTO positive_categories(name,axis,description) VALUES(?,?,?)",pc)


# sample employees
fin=cur.execute("SELECT id FROM departments WHERE name='الإدارة المالية'").fetchone()[0]
svc=cur.execute("SELECT id FROM departments WHERE name='إدارة الخدمات'").fetchone()[0]
emps=[
 ("E001","أحمد",fin,"ذكر","سعودي","1985-03-15","مدير","مدير قسم"),
 ("E002","محمد",fin,"ذكر","سعودي","1992-09-22","موظف","محاسب"),
 ("E003","خالد",svc,"ذكر","سعودي","1989-01-10","موظف","أخصائي"),
 ("E004","سارة",svc,"أنثى","سعودية","1995-06-08","موظف","أخصائي"),
]
for e in emps:
    cur.execute("INSERT OR IGNORE INTO employees(emp_no,name,department_id,gender,nationality,birth_date,job_category,job_title) VALUES(?,?,?,?,?,?,?,?)",e)
con.commit()

# seed cases only if empty
if cur.execute("SELECT COUNT(*) FROM cases").fetchone()[0]==0:
    admin=cur.execute("SELECT id FROM users WHERE username='essa'").fetchone()[0]
    p1=cur.execute("SELECT id FROM problems WHERE name='عدم الالتزام بأوقات العمل'").fetchone()[0]
    p2=cur.execute("SELECT id FROM problems WHERE name='ضعف الإنتاجية'").fetchone()[0]
    e1=cur.execute("SELECT id FROM employees WHERE emp_no='E001'").fetchone()[0]
    e2=cur.execute("SELECT id FROM employees WHERE emp_no='E002'").fetchone()[0]
    e3=cur.execute("SELECT id FROM employees WHERE emp_no='E003'").fetchone()[0]
    now=datetime.now().isoformat(timespec="seconds")
    cur.execute("INSERT INTO cases(target_type,employee_id,problem_id,priority,status,description,due_date,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                ("موظف",e1,p1,"عالية","تحليل السبب","حالة تجريبية لعدم الالتزام بأوقات العمل","2026-08-25",admin,now))
    cur.execute("INSERT INTO cases(target_type,employee_id,problem_id,priority,status,description,due_date,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                ("موظف",e2,p1,"عالية","جديدة","حالة تجريبية ثانية","2026-08-24",admin,now))
    cur.execute("INSERT INTO cases(target_type,employee_id,problem_id,priority,status,description,due_date,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                ("موظف",e3,p2,"متوسطة","الحلول والإجراءات","ضعف في الإنتاجية يحتاج متابعة","2026-09-01",admin,now))
    con.commit()

if cur.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]==0:
    now=datetime.now().isoformat(timespec="seconds")
    alerts=[
      ("تكرار مشكلة عدم الالتزام بأوقات العمل","عالي","ظهرت المشكلة في أكثر من حالة خلال الفترة الحالية",now),
      ("حالة تقترب من المهلة","متوسط","توجد حالة تستحق المتابعة قبل تجاوز موعدها",now),
    ]
    cur.executemany("INSERT INTO alerts(title,severity,details,created_at) VALUES(?,?,?,?)",alerts)

con.commit(); con.close()
print("Database initialized:",DB)
