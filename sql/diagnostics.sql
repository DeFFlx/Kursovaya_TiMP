-- PostgreSQL 16, база lab52. Каждый запрос выполняется отдельно, только чтение.
-- 01. Состав схемы, включая служебную таблицу Alembic
SELECT table_name FROM information_schema.tables
WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name;

-- 02. Объём учебного набора и обычные сдачи
SELECT count(*) AS total, count(*) FILTER (WHERE synthetic) AS synthetic_count,
       count(*) FILTER (WHERE NOT synthetic) AS regular_count,
       count(DISTINCT student_id) AS students
FROM public.submission;

-- 03. Вердикты, раздельно для двух групп
SELECT synthetic, status, count(*) AS attempts
FROM public.submission GROUP BY synthetic, status ORDER BY synthetic, status;

-- 04. Оценки, включая ещё не оценённые сдачи (NULL)
SELECT s.synthetic, g.mark, count(*) AS attempts
FROM public.submission s LEFT JOIN public.grade g ON g.submission_id = s.id
GROUP BY s.synthetic, g.mark ORDER BY s.synthetic, g.mark;

-- 05. Последние попытки. Автор указан только по внутреннему номеру
SELECT s.id, s.created AT TIME ZONE 'UTC' AS created_utc, a.id AS student_id,
       c.id AS course_id, c.title AS course, l.id AS lab_id, l.title AS lab,
       s.status, g.mark, s.synthetic
FROM public.submission s
JOIN public.account a ON a.id = s.student_id
JOIN public.lab l ON l.id = s.lab_id
JOIN public.course c ON c.id = l.course_id
LEFT JOIN public.grade g ON g.submission_id = s.id
ORDER BY s.created DESC, s.id DESC LIMIT 20;

-- 06. Результат с примером другой работы. Ожидается пустой набор
SELECT r.submission_id, r.example_id, s.lab_id AS submission_lab, e.lab_id AS example_lab
FROM public.result r JOIN public.submission s ON s.id = r.submission_id
JOIN public.example e ON e.id = r.example_id
WHERE e.lab_id <> s.lab_id;

-- 07. Проверка текущих связей и ролей. Ожидаются нули
SELECT 'submission_membership' AS rule, count(*) AS violations
FROM public.submission s JOIN public.lab l ON l.id = s.lab_id
LEFT JOIN public.enrollment e ON e.student_id = s.student_id AND e.course_id = l.course_id
WHERE e.student_id IS NULL
UNION ALL SELECT 'submission_role', count(*) FROM public.submission s
JOIN public.account a ON a.id = s.student_id JOIN public.role r ON r.id = a.role_id WHERE r.name <> 'student'
UNION ALL SELECT 'enrollment_role', count(*) FROM public.enrollment e
JOIN public.account a ON a.id = e.student_id JOIN public.role r ON r.id = a.role_id WHERE r.name <> 'student'
UNION ALL SELECT 'course_role', count(*) FROM public.course c
JOIN public.account a ON a.id = c.teacher_id JOIN public.role r ON r.id = a.role_id WHERE r.name <> 'teacher'
UNION ALL SELECT 'grade_role', count(*) FROM public.grade g
JOIN public.account a ON a.id = g.teacher_id JOIN public.role r ON r.id = a.role_id WHERE r.name <> 'teacher';

-- 08. Справочно. После переназначения автор оценки может отличаться от текущего преподавателя
SELECT count(*) AS different_current_teacher
FROM public.grade g JOIN public.submission s ON s.id = g.submission_id
JOIN public.lab l ON l.id = s.lab_id JOIN public.course c ON c.id = l.course_id
WHERE g.teacher_id <> c.teacher_id;

-- 09. Ключи и ограничения
SELECT c.contype, count(*) AS constraints, bool_and(c.convalidated) AS validated
FROM pg_catalog.pg_constraint c JOIN pg_catalog.pg_class t ON t.oid = c.conrelid
WHERE t.relnamespace = 'public'::regnamespace AND c.contype IN ('p','f','u','c')
GROUP BY c.contype ORDER BY c.contype;

-- 10. Дополнительные индексы без PK и UNIQUE
SELECT tablename, indexname, indexdef FROM pg_catalog.pg_indexes i
WHERE schemaname = 'public' AND NOT EXISTS (
    SELECT 1 FROM pg_catalog.pg_constraint c
    WHERE c.contype IN ('p','u') AND c.conindid = to_regclass(format('%I.%I',i.schemaname,i.indexname)))
ORDER BY tablename, indexname;

-- 11. Технологические права текущего подключения, без учётных данных
SELECT current_database() AS database_name, rolsuper, rolcreatedb, rolcreaterole,
       has_schema_privilege('public','CREATE') AS can_create_in_public
FROM pg_catalog.pg_roles WHERE rolname = current_user;

-- 12. Установленная ревизия
SELECT version_num FROM public.alembic_version;

-- 13. Пример для проверки фильтров без раскрытия ответов и кода
SELECT l.course_id, l.id AS lab_id, count(s.id) AS attempts,
       count(DISTINCT s.student_id) AS authors, round(avg(g.mark), 2) AS mean_mark
FROM public.lab l LEFT JOIN public.submission s ON s.lab_id = l.id
LEFT JOIN public.grade g ON g.submission_id = s.id
GROUP BY l.course_id, l.id ORDER BY l.course_id, l.id;
