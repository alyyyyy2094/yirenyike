--
-- PostgreSQL database dump
--

\restrict XtB5xELKWzYxm9cDNkUDRfnv8tdQotgZVGDKwO6DbwQlwhGZvCg4uw8nlwWzlLk

-- Dumped from database version 16.15 (Debian 16.15-1.pgdg12+2)
-- Dumped by pg_dump version 16.15 (Debian 16.15-1.pgdg12+2)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

ALTER TABLE IF EXISTS ONLY public.teacher_course DROP CONSTRAINT IF EXISTS teacher_course_tea_id_fkey;
ALTER TABLE IF EXISTS ONLY public.teacher_course DROP CONSTRAINT IF EXISTS teacher_course_course_id_fkey;
ALTER TABLE IF EXISTS ONLY public.teacher_class DROP CONSTRAINT IF EXISTS teacher_class_tea_id_fkey;
ALTER TABLE IF EXISTS ONLY public.teacher_class DROP CONSTRAINT IF EXISTS teacher_class_class_id_fkey;
ALTER TABLE IF EXISTS ONLY public.students DROP CONSTRAINT IF EXISTS students_class_id_fkey;
ALTER TABLE IF EXISTS ONLY public.student_knowledge_mastery DROP CONSTRAINT IF EXISTS student_knowledge_mastery_stu_id_fkey;
ALTER TABLE IF EXISTS ONLY public.student_knowledge_mastery DROP CONSTRAINT IF EXISTS student_knowledge_mastery_kg_id_fkey;
ALTER TABLE IF EXISTS ONLY public.student_knowledge_mastery DROP CONSTRAINT IF EXISTS student_knowledge_mastery_course_id_fkey;
ALTER TABLE IF EXISTS ONLY public.student_course_mastery DROP CONSTRAINT IF EXISTS student_course_mastery_stu_id_fkey;
ALTER TABLE IF EXISTS ONLY public.student_course_mastery DROP CONSTRAINT IF EXISTS student_course_mastery_course_id_fkey;
ALTER TABLE IF EXISTS ONLY public.questions DROP CONSTRAINT IF EXISTS questions_kg_id_fkey;
ALTER TABLE IF EXISTS ONLY public.questions DROP CONSTRAINT IF EXISTS questions_course_id_fkey;
ALTER TABLE IF EXISTS ONLY public.interaction_messages DROP CONSTRAINT IF EXISTS interaction_messages_stu_id_fkey;
ALTER TABLE IF EXISTS ONLY public.interaction_answers DROP CONSTRAINT IF EXISTS interaction_answers_tea_id_fkey;
ALTER TABLE IF EXISTS ONLY public.interaction_answers DROP CONSTRAINT IF EXISTS interaction_answers_stu_id_fkey;
ALTER TABLE IF EXISTS ONLY public.interaction_answers DROP CONSTRAINT IF EXISTS interaction_answers_msg_id_fkey;
ALTER TABLE IF EXISTS ONLY public.document_chunks DROP CONSTRAINT IF EXISTS fk_document_chunks_kg_graph;
ALTER TABLE IF EXISTS ONLY public.exercise_records DROP CONSTRAINT IF EXISTS exercise_records_stu_id_fkey;
ALTER TABLE IF EXISTS ONLY public.exercise_records DROP CONSTRAINT IF EXISTS exercise_records_question_id_fkey;
ALTER TABLE IF EXISTS ONLY public.exercise_records DROP CONSTRAINT IF EXISTS exercise_records_kg_id_fkey;
ALTER TABLE IF EXISTS ONLY public.exercise_records DROP CONSTRAINT IF EXISTS exercise_records_course_id_fkey;
ALTER TABLE IF EXISTS ONLY public.evaluation_analysis DROP CONSTRAINT IF EXISTS evaluation_analysis_stu_id_fkey;
ALTER TABLE IF EXISTS ONLY public.courses DROP CONSTRAINT IF EXISTS courses_kg_id_fkey;
DROP INDEX IF EXISTS public.ix_teacher_class_tea_id;
DROP INDEX IF EXISTS public.ix_student_knowledge_mastery_node_name;
DROP INDEX IF EXISTS public.ix_student_knowledge_mastery_kg_id;
DROP INDEX IF EXISTS public.ix_student_knowledge_mastery_course;
DROP INDEX IF EXISTS public.ix_questions_kg_node_name;
DROP INDEX IF EXISTS public.ix_questions_kg_id;
DROP INDEX IF EXISTS public.ix_questions_difficulty;
DROP INDEX IF EXISTS public.ix_questions_course_id;
DROP INDEX IF EXISTS public.ix_kg_graphs_course_id;
DROP INDEX IF EXISTS public.ix_exercise_records_stu_node;
DROP INDEX IF EXISTS public.ix_exercise_records_stu_id;
DROP INDEX IF EXISTS public.ix_exercise_records_question_id;
DROP INDEX IF EXISTS public.ix_exercise_records_kg_node_name;
DROP INDEX IF EXISTS public.ix_exercise_records_kg_id;
DROP INDEX IF EXISTS public.ix_exercise_records_course_id;
DROP INDEX IF EXISTS public.ix_evaluation_analysis_stu_id;
DROP INDEX IF EXISTS public.ix_evaluation_analysis_publisher_id;
DROP INDEX IF EXISTS public.idx_doc_chunks_embedding;
DROP INDEX IF EXISTS public.idx_doc_chunks_course;
DROP INDEX IF EXISTS public.idx_doc_chunks_chapter;
ALTER TABLE IF EXISTS ONLY public.teachers DROP CONSTRAINT IF EXISTS teachers_tea_email_key;
ALTER TABLE IF EXISTS ONLY public.teachers DROP CONSTRAINT IF EXISTS teachers_pkey;
ALTER TABLE IF EXISTS ONLY public.teacher_course DROP CONSTRAINT IF EXISTS teacher_course_pkey;
ALTER TABLE IF EXISTS ONLY public.teacher_class DROP CONSTRAINT IF EXISTS teacher_class_pkey;
ALTER TABLE IF EXISTS ONLY public.students DROP CONSTRAINT IF EXISTS students_stu_email_key;
ALTER TABLE IF EXISTS ONLY public.students DROP CONSTRAINT IF EXISTS students_pkey;
ALTER TABLE IF EXISTS ONLY public.student_knowledge_mastery DROP CONSTRAINT IF EXISTS student_knowledge_mastery_pkey;
ALTER TABLE IF EXISTS ONLY public.student_course_mastery DROP CONSTRAINT IF EXISTS student_course_mastery_pkey;
ALTER TABLE IF EXISTS ONLY public.questions DROP CONSTRAINT IF EXISTS questions_pkey;
ALTER TABLE IF EXISTS ONLY public.kg_graphs DROP CONSTRAINT IF EXISTS kg_graphs_pkey;
ALTER TABLE IF EXISTS ONLY public.kg_graphs DROP CONSTRAINT IF EXISTS kg_graphs_graph_name_key;
ALTER TABLE IF EXISTS ONLY public.interaction_messages DROP CONSTRAINT IF EXISTS interaction_messages_pkey;
ALTER TABLE IF EXISTS ONLY public.interaction_answers DROP CONSTRAINT IF EXISTS interaction_answers_pkey;
ALTER TABLE IF EXISTS ONLY public.exercise_records DROP CONSTRAINT IF EXISTS exercise_records_pkey;
ALTER TABLE IF EXISTS ONLY public.evaluation_analysis DROP CONSTRAINT IF EXISTS evaluation_analysis_pkey;
ALTER TABLE IF EXISTS ONLY public.document_chunks DROP CONSTRAINT IF EXISTS document_chunks_pkey;
ALTER TABLE IF EXISTS ONLY public.courses DROP CONSTRAINT IF EXISTS courses_pkey;
ALTER TABLE IF EXISTS ONLY public.courses DROP CONSTRAINT IF EXISTS courses_kg_id_key;
ALTER TABLE IF EXISTS ONLY public.courses DROP CONSTRAINT IF EXISTS courses_course_name_key;
ALTER TABLE IF EXISTS ONLY public.classes DROP CONSTRAINT IF EXISTS classes_pkey;
ALTER TABLE IF EXISTS ONLY public.classes DROP CONSTRAINT IF EXISTS classes_class_name_key;
ALTER TABLE IF EXISTS ONLY public.alembic_version DROP CONSTRAINT IF EXISTS alembic_version_pkc;
ALTER TABLE IF EXISTS ONLY kg_binary_tree_2bf8c516._ag_label_vertex DROP CONSTRAINT IF EXISTS _ag_label_vertex_pkey;
ALTER TABLE IF EXISTS ONLY kg_binary_tree_2bf8c516._ag_label_edge DROP CONSTRAINT IF EXISTS _ag_label_edge_pkey;
ALTER TABLE IF EXISTS public.teachers ALTER COLUMN tea_id DROP DEFAULT;
ALTER TABLE IF EXISTS public.students ALTER COLUMN stu_id DROP DEFAULT;
ALTER TABLE IF EXISTS public.questions ALTER COLUMN question_id DROP DEFAULT;
ALTER TABLE IF EXISTS public.kg_graphs ALTER COLUMN id DROP DEFAULT;
ALTER TABLE IF EXISTS public.interaction_messages ALTER COLUMN msg_id DROP DEFAULT;
ALTER TABLE IF EXISTS public.interaction_answers ALTER COLUMN answer_id DROP DEFAULT;
ALTER TABLE IF EXISTS public.exercise_records ALTER COLUMN do_id DROP DEFAULT;
ALTER TABLE IF EXISTS public.evaluation_analysis ALTER COLUMN ea_id DROP DEFAULT;
ALTER TABLE IF EXISTS public.courses ALTER COLUMN course_id DROP DEFAULT;
ALTER TABLE IF EXISTS public.classes ALTER COLUMN class_id DROP DEFAULT;
ALTER TABLE IF EXISTS kg_binary_tree_2bf8c516._ag_label_vertex ALTER COLUMN id DROP DEFAULT;
ALTER TABLE IF EXISTS kg_binary_tree_2bf8c516._ag_label_edge ALTER COLUMN id DROP DEFAULT;
ALTER TABLE IF EXISTS kg_binary_tree_2bf8c516."RELATION" ALTER COLUMN properties DROP DEFAULT;
ALTER TABLE IF EXISTS kg_binary_tree_2bf8c516."RELATION" ALTER COLUMN id DROP DEFAULT;
ALTER TABLE IF EXISTS kg_binary_tree_2bf8c516."Entity" ALTER COLUMN properties DROP DEFAULT;
ALTER TABLE IF EXISTS kg_binary_tree_2bf8c516."Entity" ALTER COLUMN id DROP DEFAULT;
DROP SEQUENCE IF EXISTS public.teachers_tea_id_seq;
DROP TABLE IF EXISTS public.teachers;
DROP TABLE IF EXISTS public.teacher_course;
DROP TABLE IF EXISTS public.teacher_class;
DROP SEQUENCE IF EXISTS public.students_stu_id_seq;
DROP TABLE IF EXISTS public.students;
DROP TABLE IF EXISTS public.student_knowledge_mastery;
DROP TABLE IF EXISTS public.student_course_mastery;
DROP SEQUENCE IF EXISTS public.questions_question_id_seq;
DROP TABLE IF EXISTS public.questions;
DROP SEQUENCE IF EXISTS public.kg_graphs_id_seq;
DROP TABLE IF EXISTS public.kg_graphs;
DROP SEQUENCE IF EXISTS public.interaction_messages_msg_id_seq;
DROP TABLE IF EXISTS public.interaction_messages;
DROP SEQUENCE IF EXISTS public.interaction_answers_answer_id_seq;
DROP TABLE IF EXISTS public.interaction_answers;
DROP SEQUENCE IF EXISTS public.exercise_records_do_id_seq;
DROP TABLE IF EXISTS public.exercise_records;
DROP SEQUENCE IF EXISTS public.evaluation_analysis_ea_id_seq;
DROP TABLE IF EXISTS public.evaluation_analysis;
DROP TABLE IF EXISTS public.document_chunks;
DROP SEQUENCE IF EXISTS public.courses_course_id_seq;
DROP TABLE IF EXISTS public.courses;
DROP SEQUENCE IF EXISTS public.classes_class_id_seq;
DROP TABLE IF EXISTS public.classes;
DROP TABLE IF EXISTS public.alembic_version;
DROP SEQUENCE IF EXISTS kg_binary_tree_2bf8c516._label_id_seq;
DROP SEQUENCE IF EXISTS kg_binary_tree_2bf8c516._ag_label_vertex_id_seq;
DROP SEQUENCE IF EXISTS kg_binary_tree_2bf8c516._ag_label_edge_id_seq;
DROP SEQUENCE IF EXISTS kg_binary_tree_2bf8c516."RELATION_id_seq";
DROP TABLE IF EXISTS kg_binary_tree_2bf8c516."RELATION";
DROP TABLE IF EXISTS kg_binary_tree_2bf8c516._ag_label_edge;
DROP SEQUENCE IF EXISTS kg_binary_tree_2bf8c516."Entity_id_seq";
DROP TABLE IF EXISTS kg_binary_tree_2bf8c516."Entity";
DROP TABLE IF EXISTS kg_binary_tree_2bf8c516._ag_label_vertex;
DROP EXTENSION IF EXISTS vector;
DROP EXTENSION IF EXISTS pg_trgm;
DROP EXTENSION IF EXISTS age;
DROP SCHEMA IF EXISTS kg_binary_tree_2bf8c516;
DROP SCHEMA IF EXISTS ag_catalog;
--
-- Name: ag_catalog; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA ag_catalog;


--
-- Name: kg_binary_tree_2bf8c516; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA kg_binary_tree_2bf8c516;


--
-- Name: age; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS age WITH SCHEMA ag_catalog;


--
-- Name: EXTENSION age; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION age IS 'AGE database extension';


--
-- Name: pg_trgm; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public;


--
-- Name: EXTENSION pg_trgm; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION pg_trgm IS 'text similarity measurement and index searching based on trigrams';


--
-- Name: vector; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;


--
-- Name: EXTENSION vector; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION vector IS 'vector data type and ivfflat and hnsw access methods';


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: _ag_label_vertex; Type: TABLE; Schema: kg_binary_tree_2bf8c516; Owner: -
--

CREATE TABLE kg_binary_tree_2bf8c516._ag_label_vertex (
    id ag_catalog.graphid NOT NULL,
    properties ag_catalog.agtype DEFAULT ag_catalog.agtype_build_map() NOT NULL
);


--
-- Name: Entity; Type: TABLE; Schema: kg_binary_tree_2bf8c516; Owner: -
--

CREATE TABLE kg_binary_tree_2bf8c516."Entity" (
)
INHERITS (kg_binary_tree_2bf8c516._ag_label_vertex);


--
-- Name: Entity_id_seq; Type: SEQUENCE; Schema: kg_binary_tree_2bf8c516; Owner: -
--

CREATE SEQUENCE kg_binary_tree_2bf8c516."Entity_id_seq"
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    MAXVALUE 281474976710655
    CACHE 1;


--
-- Name: Entity_id_seq; Type: SEQUENCE OWNED BY; Schema: kg_binary_tree_2bf8c516; Owner: -
--

ALTER SEQUENCE kg_binary_tree_2bf8c516."Entity_id_seq" OWNED BY kg_binary_tree_2bf8c516."Entity".id;


--
-- Name: _ag_label_edge; Type: TABLE; Schema: kg_binary_tree_2bf8c516; Owner: -
--

CREATE TABLE kg_binary_tree_2bf8c516._ag_label_edge (
    id ag_catalog.graphid NOT NULL,
    start_id ag_catalog.graphid NOT NULL,
    end_id ag_catalog.graphid NOT NULL,
    properties ag_catalog.agtype DEFAULT ag_catalog.agtype_build_map() NOT NULL
);


--
-- Name: RELATION; Type: TABLE; Schema: kg_binary_tree_2bf8c516; Owner: -
--

CREATE TABLE kg_binary_tree_2bf8c516."RELATION" (
)
INHERITS (kg_binary_tree_2bf8c516._ag_label_edge);


--
-- Name: RELATION_id_seq; Type: SEQUENCE; Schema: kg_binary_tree_2bf8c516; Owner: -
--

CREATE SEQUENCE kg_binary_tree_2bf8c516."RELATION_id_seq"
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    MAXVALUE 281474976710655
    CACHE 1;


--
-- Name: RELATION_id_seq; Type: SEQUENCE OWNED BY; Schema: kg_binary_tree_2bf8c516; Owner: -
--

ALTER SEQUENCE kg_binary_tree_2bf8c516."RELATION_id_seq" OWNED BY kg_binary_tree_2bf8c516."RELATION".id;


--
-- Name: _ag_label_edge_id_seq; Type: SEQUENCE; Schema: kg_binary_tree_2bf8c516; Owner: -
--

CREATE SEQUENCE kg_binary_tree_2bf8c516._ag_label_edge_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    MAXVALUE 281474976710655
    CACHE 1;


--
-- Name: _ag_label_edge_id_seq; Type: SEQUENCE OWNED BY; Schema: kg_binary_tree_2bf8c516; Owner: -
--

ALTER SEQUENCE kg_binary_tree_2bf8c516._ag_label_edge_id_seq OWNED BY kg_binary_tree_2bf8c516._ag_label_edge.id;


--
-- Name: _ag_label_vertex_id_seq; Type: SEQUENCE; Schema: kg_binary_tree_2bf8c516; Owner: -
--

CREATE SEQUENCE kg_binary_tree_2bf8c516._ag_label_vertex_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    MAXVALUE 281474976710655
    CACHE 1;


--
-- Name: _ag_label_vertex_id_seq; Type: SEQUENCE OWNED BY; Schema: kg_binary_tree_2bf8c516; Owner: -
--

ALTER SEQUENCE kg_binary_tree_2bf8c516._ag_label_vertex_id_seq OWNED BY kg_binary_tree_2bf8c516._ag_label_vertex.id;


--
-- Name: _label_id_seq; Type: SEQUENCE; Schema: kg_binary_tree_2bf8c516; Owner: -
--

CREATE SEQUENCE kg_binary_tree_2bf8c516._label_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    MAXVALUE 65535
    CACHE 1
    CYCLE;


--
-- Name: alembic_version; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);


--
-- Name: classes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.classes (
    class_id bigint NOT NULL,
    class_name character varying(64) NOT NULL,
    classmates_num integer,
    created_at timestamp without time zone DEFAULT now(),
    updated_at timestamp without time zone DEFAULT now()
);


--
-- Name: classes_class_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.classes_class_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: classes_class_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.classes_class_id_seq OWNED BY public.classes.class_id;


--
-- Name: courses; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.courses (
    course_id bigint NOT NULL,
    course_name character varying(64) NOT NULL,
    course_description text,
    kg_id bigint,
    created_at timestamp without time zone DEFAULT now(),
    updated_at timestamp without time zone DEFAULT now()
);


--
-- Name: courses_course_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.courses_course_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: courses_course_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.courses_course_id_seq OWNED BY public.courses.course_id;


--
-- Name: document_chunks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.document_chunks (
    id bigint NOT NULL,
    chunk_text text NOT NULL,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    kg_graph_id bigint,
    course_id bigint,
    chunk_index integer DEFAULT 0 NOT NULL,
    parent_chunk_index integer DEFAULT 0 NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    embedding public.vector(1024)
);


--
-- Name: document_chunks_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.document_chunks ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.document_chunks_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: evaluation_analysis; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.evaluation_analysis (
    ea_id bigint NOT NULL,
    stu_id bigint NOT NULL,
    publisher_id bigint,
    publisher_name character varying(64) NOT NULL,
    ea_description text,
    created_at timestamp without time zone DEFAULT now(),
    updated_at timestamp without time zone DEFAULT now()
);


--
-- Name: evaluation_analysis_ea_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.evaluation_analysis_ea_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: evaluation_analysis_ea_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.evaluation_analysis_ea_id_seq OWNED BY public.evaluation_analysis.ea_id;


--
-- Name: exercise_records; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.exercise_records (
    do_id bigint NOT NULL,
    question_id bigint NOT NULL,
    stu_id bigint NOT NULL,
    kg_node_name character varying(128),
    do_stu_answer text NOT NULL,
    do_score double precision,
    created_at timestamp without time zone DEFAULT now(),
    kg_id bigint,
    course_id bigint,
    question_type character varying(32),
    question_difficulty smallint,
    do_istrue boolean,
    iserror_firstly boolean,
    CONSTRAINT ck_do_score_range CHECK (((do_score >= (0.0)::double precision) AND (do_score <= (10.0)::double precision)))
);


--
-- Name: exercise_records_do_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.exercise_records_do_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: exercise_records_do_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.exercise_records_do_id_seq OWNED BY public.exercise_records.do_id;


--
-- Name: interaction_answers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.interaction_answers (
    answer_id bigint NOT NULL,
    answer_text text NOT NULL,
    msg_id bigint NOT NULL,
    stu_id bigint,
    tea_id bigint,
    created_at timestamp without time zone DEFAULT now()
);


--
-- Name: interaction_answers_answer_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.interaction_answers_answer_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: interaction_answers_answer_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.interaction_answers_answer_id_seq OWNED BY public.interaction_answers.answer_id;


--
-- Name: interaction_messages; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.interaction_messages (
    msg_id bigint NOT NULL,
    msg_texts text NOT NULL,
    stu_id bigint NOT NULL,
    answer_num integer,
    created_at timestamp without time zone DEFAULT now()
);


--
-- Name: interaction_messages_msg_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.interaction_messages_msg_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: interaction_messages_msg_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.interaction_messages_msg_id_seq OWNED BY public.interaction_messages.msg_id;


--
-- Name: kg_graphs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.kg_graphs (
    id bigint NOT NULL,
    graph_name character varying(128) NOT NULL,
    original_filename character varying(256) NOT NULL,
    file_path character varying(512),
    node_count integer DEFAULT 0,
    edge_count integer DEFAULT 0,
    chunk_count integer DEFAULT 0,
    status character varying(20) DEFAULT 'pending'::character varying,
    created_at timestamp without time zone DEFAULT now(),
    updated_at timestamp without time zone DEFAULT now(),
    course_id bigint
);


--
-- Name: kg_graphs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.kg_graphs_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: kg_graphs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.kg_graphs_id_seq OWNED BY public.kg_graphs.id;


--
-- Name: questions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.questions (
    question_id bigint NOT NULL,
    question_description text NOT NULL,
    question_answer text NOT NULL,
    question_options json,
    question_type character varying(32) NOT NULL,
    question_difficulty smallint NOT NULL,
    question_explanation text,
    course_id bigint NOT NULL,
    kg_node_name character varying(128),
    created_at timestamp without time zone DEFAULT now(),
    updated_at timestamp without time zone DEFAULT now(),
    kg_id bigint,
    CONSTRAINT ck_question_difficulty_range CHECK (((question_difficulty >= 1) AND (question_difficulty <= 5)))
);


--
-- Name: questions_question_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.questions_question_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: questions_question_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.questions_question_id_seq OWNED BY public.questions.question_id;


--
-- Name: student_course_mastery; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.student_course_mastery (
    stu_id bigint NOT NULL,
    course_id bigint NOT NULL,
    course_degree double precision NOT NULL,
    updated_at timestamp without time zone DEFAULT now(),
    course_process double precision,
    CONSTRAINT ck_course_degree_range CHECK (((course_degree >= (0.0)::double precision) AND (course_degree <= (5.0)::double precision)))
);


--
-- Name: student_knowledge_mastery; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.student_knowledge_mastery (
    stu_id bigint NOT NULL,
    kg_node_name character varying(128) NOT NULL,
    kg_degree double precision NOT NULL,
    updated_at timestamp without time zone DEFAULT now(),
    course_id bigint NOT NULL,
    kg_id bigint,
    answered_count integer,
    correct_count integer,
    CONSTRAINT ck_kg_degree_range CHECK (((kg_degree >= (0.0)::double precision) AND (kg_degree <= (5.0)::double precision)))
);


--
-- Name: students; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.students (
    stu_id bigint NOT NULL,
    stu_name character varying(64) NOT NULL,
    stu_gender character varying(4),
    stu_email character varying(128),
    stu_pwd character varying(256),
    created_at timestamp without time zone DEFAULT now(),
    updated_at timestamp without time zone DEFAULT now(),
    stu_level character varying(32),
    class_id bigint
);


--
-- Name: students_stu_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.students_stu_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: students_stu_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.students_stu_id_seq OWNED BY public.students.stu_id;


--
-- Name: teacher_class; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.teacher_class (
    class_id bigint NOT NULL,
    tea_id bigint NOT NULL,
    created_at timestamp without time zone DEFAULT now()
);


--
-- Name: teacher_course; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.teacher_course (
    tea_id bigint NOT NULL,
    course_id bigint NOT NULL,
    created_at timestamp without time zone DEFAULT now()
);


--
-- Name: teachers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.teachers (
    tea_id bigint NOT NULL,
    tea_name character varying(64) NOT NULL,
    tea_email character varying(128),
    tea_pwd character varying(256),
    created_at timestamp without time zone DEFAULT now(),
    updated_at timestamp without time zone DEFAULT now()
);


--
-- Name: teachers_tea_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.teachers_tea_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: teachers_tea_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.teachers_tea_id_seq OWNED BY public.teachers.tea_id;


--
-- Name: Entity id; Type: DEFAULT; Schema: kg_binary_tree_2bf8c516; Owner: -
--

ALTER TABLE ONLY kg_binary_tree_2bf8c516."Entity" ALTER COLUMN id SET DEFAULT ag_catalog._graphid((ag_catalog._label_id('kg_binary_tree_2bf8c516'::name, 'Entity'::name))::integer, nextval('kg_binary_tree_2bf8c516."Entity_id_seq"'::regclass));


--
-- Name: Entity properties; Type: DEFAULT; Schema: kg_binary_tree_2bf8c516; Owner: -
--

ALTER TABLE ONLY kg_binary_tree_2bf8c516."Entity" ALTER COLUMN properties SET DEFAULT ag_catalog.agtype_build_map();


--
-- Name: RELATION id; Type: DEFAULT; Schema: kg_binary_tree_2bf8c516; Owner: -
--

ALTER TABLE ONLY kg_binary_tree_2bf8c516."RELATION" ALTER COLUMN id SET DEFAULT ag_catalog._graphid((ag_catalog._label_id('kg_binary_tree_2bf8c516'::name, 'RELATION'::name))::integer, nextval('kg_binary_tree_2bf8c516."RELATION_id_seq"'::regclass));


--
-- Name: RELATION properties; Type: DEFAULT; Schema: kg_binary_tree_2bf8c516; Owner: -
--

ALTER TABLE ONLY kg_binary_tree_2bf8c516."RELATION" ALTER COLUMN properties SET DEFAULT ag_catalog.agtype_build_map();


--
-- Name: _ag_label_edge id; Type: DEFAULT; Schema: kg_binary_tree_2bf8c516; Owner: -
--

ALTER TABLE ONLY kg_binary_tree_2bf8c516._ag_label_edge ALTER COLUMN id SET DEFAULT ag_catalog._graphid((ag_catalog._label_id('kg_binary_tree_2bf8c516'::name, '_ag_label_edge'::name))::integer, nextval('kg_binary_tree_2bf8c516._ag_label_edge_id_seq'::regclass));


--
-- Name: _ag_label_vertex id; Type: DEFAULT; Schema: kg_binary_tree_2bf8c516; Owner: -
--

ALTER TABLE ONLY kg_binary_tree_2bf8c516._ag_label_vertex ALTER COLUMN id SET DEFAULT ag_catalog._graphid((ag_catalog._label_id('kg_binary_tree_2bf8c516'::name, '_ag_label_vertex'::name))::integer, nextval('kg_binary_tree_2bf8c516._ag_label_vertex_id_seq'::regclass));


--
-- Name: classes class_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.classes ALTER COLUMN class_id SET DEFAULT nextval('public.classes_class_id_seq'::regclass);


--
-- Name: courses course_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.courses ALTER COLUMN course_id SET DEFAULT nextval('public.courses_course_id_seq'::regclass);


--
-- Name: evaluation_analysis ea_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evaluation_analysis ALTER COLUMN ea_id SET DEFAULT nextval('public.evaluation_analysis_ea_id_seq'::regclass);


--
-- Name: exercise_records do_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.exercise_records ALTER COLUMN do_id SET DEFAULT nextval('public.exercise_records_do_id_seq'::regclass);


--
-- Name: interaction_answers answer_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interaction_answers ALTER COLUMN answer_id SET DEFAULT nextval('public.interaction_answers_answer_id_seq'::regclass);


--
-- Name: interaction_messages msg_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interaction_messages ALTER COLUMN msg_id SET DEFAULT nextval('public.interaction_messages_msg_id_seq'::regclass);


--
-- Name: kg_graphs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.kg_graphs ALTER COLUMN id SET DEFAULT nextval('public.kg_graphs_id_seq'::regclass);


--
-- Name: questions question_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.questions ALTER COLUMN question_id SET DEFAULT nextval('public.questions_question_id_seq'::regclass);


--
-- Name: students stu_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.students ALTER COLUMN stu_id SET DEFAULT nextval('public.students_stu_id_seq'::regclass);


--
-- Name: teachers tea_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.teachers ALTER COLUMN tea_id SET DEFAULT nextval('public.teachers_tea_id_seq'::regclass);


--
-- Data for Name: ag_graph; Type: TABLE DATA; Schema: ag_catalog; Owner: -
--

COPY ag_catalog.ag_graph (graphid, name, namespace) FROM stdin;
17685	kg_binary_tree_2bf8c516	kg_binary_tree_2bf8c516
\.


--
-- Data for Name: ag_label; Type: TABLE DATA; Schema: ag_catalog; Owner: -
--

COPY ag_catalog.ag_label (name, graph, id, kind, relation, seq_name) FROM stdin;
_ag_label_vertex	17685	1	v	kg_binary_tree_2bf8c516._ag_label_vertex	_ag_label_vertex_id_seq
_ag_label_edge	17685	2	e	kg_binary_tree_2bf8c516._ag_label_edge	_ag_label_edge_id_seq
Entity	17685	3	v	kg_binary_tree_2bf8c516."Entity"	Entity_id_seq
RELATION	17685	4	e	kg_binary_tree_2bf8c516."RELATION"	RELATION_id_seq
\.


--
-- Data for Name: Entity; Type: TABLE DATA; Schema: kg_binary_tree_2bf8c516; Owner: -
--

COPY kg_binary_tree_2bf8c516."Entity" (id, properties) FROM stdin;
844424930131969	{"id": "二叉树", "name": "二叉树", "type": "Chapter", "description": "非线性数据结构，体现一分为二分治逻辑"}
844424930131970	{"id": "二叉树常见术语", "name": "二叉树常见术语", "type": "Chapter", "description": "教材章节：二叉树常见术语"}
844424930131971	{"id": "二叉树基本操作", "name": "二叉树基本操作", "type": "Chapter", "description": "教材章节：二叉树基本操作"}
844424930131972	{"id": "初始化二叉树", "name": "初始化二叉树", "type": "Chapter", "description": "创建节点并建立引用构建二叉树"}
844424930131973	{"id": "插入与删除节点", "name": "插入与删除节点", "type": "Chapter", "description": "教材章节：插入与删除节点"}
844424930131974	{"id": "常见二叉树类型", "name": "常见二叉树类型", "type": "Chapter", "description": "教材章节：常见二叉树类型"}
844424930131975	{"id": "完美二叉树", "name": "完美二叉树", "type": "Chapter", "description": "所有层节点都被完全填满的二叉树"}
844424930131976	{"id": "完全二叉树", "name": "完全二叉树", "type": "Chapter", "description": "最底层节点从左至右连续填充的二叉树"}
844424930131977	{"id": "完满二叉树", "name": "完满二叉树", "type": "Chapter", "description": "除叶节点外其余节点都有两个子节点"}
844424930131978	{"id": "平衡二叉树", "name": "平衡二叉树", "type": "Chapter", "description": "左右子树高度差不超过1的二叉树"}
844424930131979	{"id": "二叉树的退化", "name": "二叉树的退化", "type": "Chapter", "description": "教材章节：二叉树的退化"}
844424930131980	{"id": "二叉树节点", "name": "二叉树节点", "type": "Concept", "description": "二叉树基本单元，含值及左右子节点引用"}
844424930131981	{"id": "根节点", "name": "根节点", "type": "Concept", "description": "位于二叉树顶层的节点，没有父节点"}
844424930131982	{"id": "叶节点", "name": "叶节点", "type": "Concept", "description": "没有子节点的节点，指针均指向None"}
844424930131983	{"id": "节点的度", "name": "节点的度", "type": "Concept", "description": "节点的子节点数量，二叉树中为0、1、2"}
844424930131984	{"id": "高度与深度", "name": "高度与深度", "type": "Concept", "description": "节点到最远叶节点或根节点经过的边数"}
844424930131985	{"id": "二叉树初始化", "name": "二叉树初始化", "type": "Algorithm", "description": "创建节点并建立左右指针引用"}
844424930131986	{"id": "二叉树节点插入", "name": "二叉树节点插入", "type": "Algorithm", "description": "通过修改指针在二叉树中插入节点"}
844424930131987	{"id": "二叉树节点删除", "name": "二叉树节点删除", "type": "Algorithm", "description": "通过修改指针在二叉树中删除节点"}
844424930131988	{"id": "指针", "name": "指针", "type": "Concept", "description": "用于连接二叉树节点的引用"}
844424930131989	{"id": "二叉树插入节点", "name": "二叉树插入节点", "type": "Algorithm", "description": "改变原有逻辑结构，需配合操作"}
844424930131990	{"id": "二叉树删除节点", "name": "二叉树删除节点", "type": "Algorithm", "description": "通常删除该节点及其所有子树"}
844424930131991	{"id": "满二叉树", "name": "满二叉树", "type": "DataStructure", "description": "中文社区对完美二叉树的常用称呼"}
844424930131992	{"id": "二叉搜索树", "name": "二叉搜索树", "type": "DataStructure", "description": "左子树小于根、右子树大于根的二叉树"}
\.


--
-- Data for Name: RELATION; Type: TABLE DATA; Schema: kg_binary_tree_2bf8c516; Owner: -
--

COPY kg_binary_tree_2bf8c516."RELATION" (id, start_id, end_id, properties) FROM stdin;
1125899906842625	844424930131969	844424930131970	{"description": "二叉树包含二叉树常见术语", "relationship_name": "包含"}
1125899906842626	844424930131969	844424930131971	{"description": "二叉树包含二叉树基本操作", "relationship_name": "包含"}
1125899906842627	844424930131969	844424930131974	{"description": "二叉树包含常见二叉树类型", "relationship_name": "包含"}
1125899906842628	844424930131969	844424930131979	{"description": "二叉树包含二叉树的退化", "relationship_name": "包含"}
1125899906842629	844424930131969	844424930131980	{"description": "二叉树包含二叉树节点", "relationship_name": "包含"}
1125899906842630	844424930131969	844424930131969	{"description": "二叉树包含二叉树", "relationship_name": "包含"}
1125899906842631	844424930131970	844424930131969	{"description": "二叉树常见术语包含二叉树", "relationship_name": "包含"}
1125899906842632	844424930131970	844424930131981	{"description": "二叉树常见术语包含根节点", "relationship_name": "包含"}
1125899906842633	844424930131970	844424930131982	{"description": "二叉树常见术语包含叶节点", "relationship_name": "包含"}
1125899906842634	844424930131970	844424930131983	{"description": "二叉树常见术语包含节点的度", "relationship_name": "包含"}
1125899906842635	844424930131970	844424930131984	{"description": "二叉树常见术语包含高度与深度", "relationship_name": "包含"}
1125899906842636	844424930131971	844424930131972	{"description": "二叉树基本操作包含初始化二叉树", "relationship_name": "包含"}
1125899906842637	844424930131971	844424930131973	{"description": "二叉树基本操作包含插入与删除节点", "relationship_name": "包含"}
1125899906842638	844424930131972	844424930131980	{"description": "初始化二叉树包含二叉树节点", "relationship_name": "包含"}
1125899906842639	844424930131972	844424930131969	{"description": "初始化二叉树包含二叉树", "relationship_name": "包含"}
1125899906842640	844424930131972	844424930131972	{"description": "初始化二叉树包含初始化二叉树", "relationship_name": "包含"}
1125899906842641	844424930131972	844424930131985	{"description": "初始化二叉树包含二叉树初始化", "relationship_name": "包含"}
1125899906842642	844424930131973	844424930131986	{"description": "插入与删除节点包含二叉树节点插入", "relationship_name": "包含"}
1125899906842643	844424930131973	844424930131987	{"description": "插入与删除节点包含二叉树节点删除", "relationship_name": "包含"}
1125899906842644	844424930131973	844424930131988	{"description": "插入与删除节点包含指针", "relationship_name": "包含"}
1125899906842645	844424930131973	844424930131980	{"description": "插入与删除节点包含二叉树节点", "relationship_name": "包含"}
1125899906842646	844424930131973	844424930131989	{"description": "插入与删除节点包含二叉树插入节点", "relationship_name": "包含"}
1125899906842647	844424930131973	844424930131990	{"description": "插入与删除节点包含二叉树删除节点", "relationship_name": "包含"}
1125899906842648	844424930131974	844424930131975	{"description": "常见二叉树类型包含完美二叉树", "relationship_name": "包含"}
1125899906842649	844424930131974	844424930131976	{"description": "常见二叉树类型包含完全二叉树", "relationship_name": "包含"}
1125899906842650	844424930131974	844424930131977	{"description": "常见二叉树类型包含完满二叉树", "relationship_name": "包含"}
1125899906842651	844424930131974	844424930131978	{"description": "常见二叉树类型包含平衡二叉树", "relationship_name": "包含"}
1125899906842652	844424930131974	844424930131991	{"description": "常见二叉树类型包含满二叉树", "relationship_name": "包含"}
1125899906842653	844424930131974	844424930131992	{"description": "常见二叉树类型包含二叉搜索树", "relationship_name": "包含"}
1125899906842654	844424930131975	844424930131976	{"description": "完美二叉树也是一棵完全二叉树", "relationship_name": "属于"}
1125899906842655	844424930131975	844424930131975	{"description": "完美二叉树包含完美二叉树", "relationship_name": "包含"}
1125899906842656	844424930131975	844424930131991	{"description": "完美二叉树包含满二叉树", "relationship_name": "包含"}
1125899906842657	844424930131976	844424930131992	{"description": "均为常见二叉树类型", "relationship_name": "属于"}
1125899906842658	844424930131976	844424930131976	{"description": "完全二叉树包含完全二叉树", "relationship_name": "包含"}
1125899906842659	844424930131976	844424930131975	{"description": "完全二叉树包含完美二叉树", "relationship_name": "包含"}
1125899906842660	844424930131977	844424930131982	{"description": "除叶节点外其余节点都有两个子节点", "relationship_name": "包含"}
1125899906842661	844424930131977	844424930131977	{"description": "完满二叉树包含完满二叉树", "relationship_name": "包含"}
1125899906842662	844424930131978	844424930131992	{"description": "平衡二叉树常基于二叉搜索树", "relationship_name": "基于"}
1125899906842663	844424930131978	844424930131978	{"description": "平衡二叉树包含平衡二叉树", "relationship_name": "包含"}
1125899906842664	844424930131980	844424930131981	{"description": "根节点是二叉树节点的一种特殊类型，理解根节点的概念需要先掌握二叉树节点的定义。", "relationship_name": "依赖"}
1125899906842665	844424930131980	844424930131982	{"description": "叶节点是二叉树节点的一种特殊类型，理解叶节点的概念需要先掌握二叉树节点的定义。", "relationship_name": "依赖"}
1125899906842666	844424930131980	844424930131983	{"description": "节点的度是描述二叉树节点子节点数量的属性，理解该概念需要先掌握二叉树节点的定义。", "relationship_name": "依赖"}
1125899906842667	844424930131980	844424930131984	{"description": "高度与深度是描述二叉树节点层次关系的度量，理解这些概念需要先掌握二叉树节点的定义。", "relationship_name": "依赖"}
1125899906842668	844424930131980	844424930131985	{"description": "初始化二叉树需要先理解二叉树节点的定义和结构，因为初始化过程涉及创建和连接节点。", "relationship_name": "依赖"}
1125899906842669	844424930131980	844424930131986	{"description": "插入节点操作需要先理解二叉树节点的结构定义，才能正确地创建新节点并将其链接到树中。", "relationship_name": "依赖"}
1125899906842670	844424930131980	844424930131987	{"description": "删除节点操作需要先理解二叉树节点的结构定义，才能正确地定位、移除节点并处理其子节点。", "relationship_name": "依赖"}
1125899906842671	844424930131981	844424930131969	{"description": "根节点是二叉树的组成部分", "relationship_name": "属于"}
1125899906842672	844424930131981	844424930131986	{"description": "插入节点时需要确定新节点相对于根节点的位置，因此必须先理解根节点的概念。", "relationship_name": "依赖"}
1125899906842673	844424930131982	844424930131969	{"description": "叶节点是二叉树的组成部分", "relationship_name": "属于"}
1125899906842674	844424930131982	844424930131987	{"description": "删除节点时可能需要处理叶节点的特殊情况，因此必须先理解叶节点的概念。", "relationship_name": "依赖"}
1125899906842675	844424930131983	844424930131969	{"description": "节点的度是二叉树的术语", "relationship_name": "属于"}
1125899906842676	844424930131983	844424930131986	{"description": "插入节点会改变父节点的度，因此需要先理解节点的度的定义。", "relationship_name": "依赖"}
1125899906842677	844424930131983	844424930131987	{"description": "删除节点会改变父节点的度，因此需要先理解节点的度的定义。", "relationship_name": "依赖"}
1125899906842678	844424930131984	844424930131969	{"description": "高度与深度是二叉树的术语", "relationship_name": "属于"}
1125899906842679	844424930131984	844424930131986	{"description": "插入节点可能影响树的高度和节点的深度，因此需要先理解高度与深度的概念。", "relationship_name": "依赖"}
1125899906842680	844424930131985	844424930131980	{"description": "初始化时创建节点", "relationship_name": "使用"}
1125899906842681	844424930131985	844424930131969	{"description": "通过指针引用构建二叉树", "relationship_name": "实现"}
1125899906842682	844424930131985	844424930131986	{"description": "插入节点是在已有二叉树上进行的操作，因此需要先掌握二叉树的初始化方法，才能构建一棵树并向其中插入节点。", "relationship_name": "依赖"}
1125899906842683	844424930131985	844424930131987	{"description": "删除节点是在已有二叉树上进行的操作，因此需要先掌握二叉树的初始化方法，才能构建一棵树并从中删除节点。", "relationship_name": "依赖"}
1125899906842684	844424930131986	844424930131988	{"description": "通过修改指针实现插入", "relationship_name": "基于"}
1125899906842685	844424930131986	844424930131980	{"description": "插入操作作用于节点", "relationship_name": "使用"}
1125899906842686	844424930131987	844424930131988	{"description": "通过修改指针实现删除", "relationship_name": "基于"}
1125899906842687	844424930131987	844424930131980	{"description": "删除操作作用于节点", "relationship_name": "使用"}
1125899906842688	844424930131989	844424930131980	{"description": "插入操作作用于节点", "relationship_name": "使用"}
1125899906842689	844424930131990	844424930131980	{"description": "删除操作作用于节点", "relationship_name": "使用"}
1125899906842690	844424930131991	844424930131976	{"description": "满二叉树是完全二叉树的特例", "relationship_name": "属于"}
1125899906842691	844424930131991	844424930131975	{"description": "满二叉树是完美二叉树的别称", "relationship_name": "属于"}
\.


--
-- Data for Name: _ag_label_edge; Type: TABLE DATA; Schema: kg_binary_tree_2bf8c516; Owner: -
--

COPY kg_binary_tree_2bf8c516._ag_label_edge (id, start_id, end_id, properties) FROM stdin;
\.


--
-- Data for Name: _ag_label_vertex; Type: TABLE DATA; Schema: kg_binary_tree_2bf8c516; Owner: -
--

COPY kg_binary_tree_2bf8c516._ag_label_vertex (id, properties) FROM stdin;
\.


--
-- Data for Name: alembic_version; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.alembic_version (version_num) FROM stdin;
e009f41224c9
\.


--
-- Data for Name: classes; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.classes (class_id, class_name, classmates_num, created_at, updated_at) FROM stdin;
\.


--
-- Data for Name: courses; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.courses (course_id, course_name, course_description, kg_id, created_at, updated_at) FROM stdin;
\.


--
-- Data for Name: document_chunks; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.document_chunks (id, chunk_text, metadata, kg_graph_id, course_id, chunk_index, parent_chunk_index, created_at, embedding) FROM stdin;
\.


--
-- Data for Name: evaluation_analysis; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.evaluation_analysis (ea_id, stu_id, publisher_id, publisher_name, ea_description, created_at, updated_at) FROM stdin;
1	1	\N	AI	{"summary": "学生ID=1当前所有维度数据均缺失：无综合评级记录、无知识点掌握度数据、无错题记录、无错题知识点分布。无法判断其真实学习水平，可能是新用户、未开始练习或数据未同步。当前数据不足，无法给出有效诊断，建议先完成一次完整测评或练习以生成数据。", "weakness_analysis": "因四个工具均返回空数据，无法定位任何具体薄弱知识点，也无错题或掌握度数据可供引用，暂无法确认短板所在。", "improvement_suggestions": "建议尽快完成一次408全科摸底测评，覆盖数据结构、计算机组成原理、操作系统、计算机网络四大模块，以生成评级、掌握度与错题数据；随后定期练习并复盘错题，待数据积累后重新分析。", "comprehensive_rating": "E", "priority_focus": ["数据结构", "计算机组成原理", "操作系统"]}	2026-09-30 13:34:23.987643	2026-09-30 13:34:23.987643
\.


--
-- Data for Name: exercise_records; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.exercise_records (do_id, question_id, stu_id, kg_node_name, do_stu_answer, do_score, created_at, kg_id, course_id, question_type, question_difficulty, do_istrue, iserror_firstly) FROM stdin;
\.


--
-- Data for Name: interaction_answers; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.interaction_answers (answer_id, answer_text, msg_id, stu_id, tea_id, created_at) FROM stdin;
\.


--
-- Data for Name: interaction_messages; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.interaction_messages (msg_id, msg_texts, stu_id, answer_num, created_at) FROM stdin;
\.


--
-- Data for Name: kg_graphs; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.kg_graphs (id, graph_name, original_filename, file_path, node_count, edge_count, chunk_count, status, created_at, updated_at, course_id) FROM stdin;
1	kg_binary_tree_2bf8c516	binary_tree.md	C:\\Users\\ADMIN\\AppData\\Local\\Temp\\kg_uploads\\binary_tree.md	24	67	17	completed	2026-09-30 12:53:47.268224	2026-09-30 12:54:22.609487	\N
\.


--
-- Data for Name: questions; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.questions (question_id, question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_node_name, created_at, updated_at, kg_id) FROM stdin;
\.


--
-- Data for Name: student_course_mastery; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.student_course_mastery (stu_id, course_id, course_degree, updated_at, course_process) FROM stdin;
\.


--
-- Data for Name: student_knowledge_mastery; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.student_knowledge_mastery (stu_id, kg_node_name, kg_degree, updated_at, course_id, kg_id, answered_count, correct_count) FROM stdin;
\.


--
-- Data for Name: students; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.students (stu_id, stu_name, stu_gender, stu_email, stu_pwd, created_at, updated_at, stu_level, class_id) FROM stdin;
2	projtest	\N	newproj@test.com	$2b$12$F3VhtNAWC9WFAj/j8jtva.vA7DyI3dg6ZIX2uAG0iyjYIem7twmkC	2026-10-03 03:55:26.229724	2026-10-03 03:55:26.229724	\N	\N
1	verify	\N	verify@test.com	$2b$12$Ya9j03ybc3VU1zQD4dY/qu/y2Kbr2HaoZO6QAvgvS/mviwSI0RCU2	2026-09-29 16:31:25.394769	2026-10-03 11:07:11.118183	E	\N
\.


--
-- Data for Name: teacher_class; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.teacher_class (class_id, tea_id, created_at) FROM stdin;
\.


--
-- Data for Name: teacher_course; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.teacher_course (tea_id, course_id, created_at) FROM stdin;
\.


--
-- Data for Name: teachers; Type: TABLE DATA; Schema: public; Owner: -
--

COPY public.teachers (tea_id, tea_name, tea_email, tea_pwd, created_at, updated_at) FROM stdin;
1	verifytea	tea@test.com	$2b$12$nJJ4.FJM5jFXGNbd61Y4AuDMDIm/YUQFGF6203wdbco1eHxR6dUUu	2026-09-29 16:28:04.547904	2026-09-29 16:28:04.547904
\.


--
-- Name: Entity_id_seq; Type: SEQUENCE SET; Schema: kg_binary_tree_2bf8c516; Owner: -
--

SELECT pg_catalog.setval('kg_binary_tree_2bf8c516."Entity_id_seq"', 24, true);


--
-- Name: RELATION_id_seq; Type: SEQUENCE SET; Schema: kg_binary_tree_2bf8c516; Owner: -
--

SELECT pg_catalog.setval('kg_binary_tree_2bf8c516."RELATION_id_seq"', 67, true);


--
-- Name: _ag_label_edge_id_seq; Type: SEQUENCE SET; Schema: kg_binary_tree_2bf8c516; Owner: -
--

SELECT pg_catalog.setval('kg_binary_tree_2bf8c516._ag_label_edge_id_seq', 1, false);


--
-- Name: _ag_label_vertex_id_seq; Type: SEQUENCE SET; Schema: kg_binary_tree_2bf8c516; Owner: -
--

SELECT pg_catalog.setval('kg_binary_tree_2bf8c516._ag_label_vertex_id_seq', 1, false);


--
-- Name: _label_id_seq; Type: SEQUENCE SET; Schema: kg_binary_tree_2bf8c516; Owner: -
--

SELECT pg_catalog.setval('kg_binary_tree_2bf8c516._label_id_seq', 4, true);


--
-- Name: classes_class_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.classes_class_id_seq', 1, false);


--
-- Name: courses_course_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.courses_course_id_seq', 1, false);


--
-- Name: document_chunks_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.document_chunks_id_seq', 1, false);


--
-- Name: evaluation_analysis_ea_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.evaluation_analysis_ea_id_seq', 1, true);


--
-- Name: exercise_records_do_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.exercise_records_do_id_seq', 1, false);


--
-- Name: interaction_answers_answer_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.interaction_answers_answer_id_seq', 1, false);


--
-- Name: interaction_messages_msg_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.interaction_messages_msg_id_seq', 1, false);


--
-- Name: kg_graphs_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.kg_graphs_id_seq', 2, true);


--
-- Name: questions_question_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.questions_question_id_seq', 1, false);


--
-- Name: students_stu_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.students_stu_id_seq', 2, true);


--
-- Name: teachers_tea_id_seq; Type: SEQUENCE SET; Schema: public; Owner: -
--

SELECT pg_catalog.setval('public.teachers_tea_id_seq', 1, true);


--
-- Name: _ag_label_edge _ag_label_edge_pkey; Type: CONSTRAINT; Schema: kg_binary_tree_2bf8c516; Owner: -
--

ALTER TABLE ONLY kg_binary_tree_2bf8c516._ag_label_edge
    ADD CONSTRAINT _ag_label_edge_pkey PRIMARY KEY (id);


--
-- Name: _ag_label_vertex _ag_label_vertex_pkey; Type: CONSTRAINT; Schema: kg_binary_tree_2bf8c516; Owner: -
--

ALTER TABLE ONLY kg_binary_tree_2bf8c516._ag_label_vertex
    ADD CONSTRAINT _ag_label_vertex_pkey PRIMARY KEY (id);


--
-- Name: alembic_version alembic_version_pkc; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);


--
-- Name: classes classes_class_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.classes
    ADD CONSTRAINT classes_class_name_key UNIQUE (class_name);


--
-- Name: classes classes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.classes
    ADD CONSTRAINT classes_pkey PRIMARY KEY (class_id);


--
-- Name: courses courses_course_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.courses
    ADD CONSTRAINT courses_course_name_key UNIQUE (course_name);


--
-- Name: courses courses_kg_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.courses
    ADD CONSTRAINT courses_kg_id_key UNIQUE (kg_id);


--
-- Name: courses courses_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.courses
    ADD CONSTRAINT courses_pkey PRIMARY KEY (course_id);


--
-- Name: document_chunks document_chunks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_chunks
    ADD CONSTRAINT document_chunks_pkey PRIMARY KEY (id);


--
-- Name: evaluation_analysis evaluation_analysis_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evaluation_analysis
    ADD CONSTRAINT evaluation_analysis_pkey PRIMARY KEY (ea_id);


--
-- Name: exercise_records exercise_records_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.exercise_records
    ADD CONSTRAINT exercise_records_pkey PRIMARY KEY (do_id);


--
-- Name: interaction_answers interaction_answers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interaction_answers
    ADD CONSTRAINT interaction_answers_pkey PRIMARY KEY (answer_id);


--
-- Name: interaction_messages interaction_messages_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interaction_messages
    ADD CONSTRAINT interaction_messages_pkey PRIMARY KEY (msg_id);


--
-- Name: kg_graphs kg_graphs_graph_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.kg_graphs
    ADD CONSTRAINT kg_graphs_graph_name_key UNIQUE (graph_name);


--
-- Name: kg_graphs kg_graphs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.kg_graphs
    ADD CONSTRAINT kg_graphs_pkey PRIMARY KEY (id);


--
-- Name: questions questions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.questions
    ADD CONSTRAINT questions_pkey PRIMARY KEY (question_id);


--
-- Name: student_course_mastery student_course_mastery_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.student_course_mastery
    ADD CONSTRAINT student_course_mastery_pkey PRIMARY KEY (stu_id, course_id);


--
-- Name: student_knowledge_mastery student_knowledge_mastery_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.student_knowledge_mastery
    ADD CONSTRAINT student_knowledge_mastery_pkey PRIMARY KEY (stu_id, kg_node_name);


--
-- Name: students students_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.students
    ADD CONSTRAINT students_pkey PRIMARY KEY (stu_id);


--
-- Name: students students_stu_email_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.students
    ADD CONSTRAINT students_stu_email_key UNIQUE (stu_email);


--
-- Name: teacher_class teacher_class_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.teacher_class
    ADD CONSTRAINT teacher_class_pkey PRIMARY KEY (class_id, tea_id);


--
-- Name: teacher_course teacher_course_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.teacher_course
    ADD CONSTRAINT teacher_course_pkey PRIMARY KEY (tea_id, course_id);


--
-- Name: teachers teachers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.teachers
    ADD CONSTRAINT teachers_pkey PRIMARY KEY (tea_id);


--
-- Name: teachers teachers_tea_email_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.teachers
    ADD CONSTRAINT teachers_tea_email_key UNIQUE (tea_email);


--
-- Name: idx_doc_chunks_chapter; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_doc_chunks_chapter ON public.document_chunks USING gin (((metadata ->> 'chapter_path'::text)) public.gin_trgm_ops);


--
-- Name: idx_doc_chunks_course; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_doc_chunks_course ON public.document_chunks USING btree (course_id);


--
-- Name: idx_doc_chunks_embedding; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_doc_chunks_embedding ON public.document_chunks USING hnsw (embedding public.vector_cosine_ops) WITH (m='16', ef_construction='200');


--
-- Name: ix_evaluation_analysis_publisher_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_evaluation_analysis_publisher_id ON public.evaluation_analysis USING btree (publisher_id);


--
-- Name: ix_evaluation_analysis_stu_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_evaluation_analysis_stu_id ON public.evaluation_analysis USING btree (stu_id);


--
-- Name: ix_exercise_records_course_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_exercise_records_course_id ON public.exercise_records USING btree (course_id);


--
-- Name: ix_exercise_records_kg_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_exercise_records_kg_id ON public.exercise_records USING btree (kg_id);


--
-- Name: ix_exercise_records_kg_node_name; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_exercise_records_kg_node_name ON public.exercise_records USING btree (kg_node_name);


--
-- Name: ix_exercise_records_question_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_exercise_records_question_id ON public.exercise_records USING btree (question_id);


--
-- Name: ix_exercise_records_stu_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_exercise_records_stu_id ON public.exercise_records USING btree (stu_id);


--
-- Name: ix_exercise_records_stu_node; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_exercise_records_stu_node ON public.exercise_records USING btree (stu_id, kg_node_name);


--
-- Name: ix_kg_graphs_course_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_kg_graphs_course_id ON public.kg_graphs USING btree (course_id);


--
-- Name: ix_questions_course_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_questions_course_id ON public.questions USING btree (course_id);


--
-- Name: ix_questions_difficulty; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_questions_difficulty ON public.questions USING btree (question_difficulty);


--
-- Name: ix_questions_kg_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_questions_kg_id ON public.questions USING btree (kg_id);


--
-- Name: ix_questions_kg_node_name; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_questions_kg_node_name ON public.questions USING btree (kg_node_name);


--
-- Name: ix_student_knowledge_mastery_course; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_student_knowledge_mastery_course ON public.student_knowledge_mastery USING btree (course_id);


--
-- Name: ix_student_knowledge_mastery_kg_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_student_knowledge_mastery_kg_id ON public.student_knowledge_mastery USING btree (kg_id);


--
-- Name: ix_student_knowledge_mastery_node_name; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_student_knowledge_mastery_node_name ON public.student_knowledge_mastery USING btree (kg_node_name);


--
-- Name: ix_teacher_class_tea_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_teacher_class_tea_id ON public.teacher_class USING btree (tea_id);


--
-- Name: courses courses_kg_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.courses
    ADD CONSTRAINT courses_kg_id_fkey FOREIGN KEY (kg_id) REFERENCES public.kg_graphs(id);


--
-- Name: evaluation_analysis evaluation_analysis_stu_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evaluation_analysis
    ADD CONSTRAINT evaluation_analysis_stu_id_fkey FOREIGN KEY (stu_id) REFERENCES public.students(stu_id);


--
-- Name: exercise_records exercise_records_course_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.exercise_records
    ADD CONSTRAINT exercise_records_course_id_fkey FOREIGN KEY (course_id) REFERENCES public.courses(course_id);


--
-- Name: exercise_records exercise_records_kg_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.exercise_records
    ADD CONSTRAINT exercise_records_kg_id_fkey FOREIGN KEY (kg_id) REFERENCES public.kg_graphs(id);


--
-- Name: exercise_records exercise_records_question_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.exercise_records
    ADD CONSTRAINT exercise_records_question_id_fkey FOREIGN KEY (question_id) REFERENCES public.questions(question_id);


--
-- Name: exercise_records exercise_records_stu_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.exercise_records
    ADD CONSTRAINT exercise_records_stu_id_fkey FOREIGN KEY (stu_id) REFERENCES public.students(stu_id);


--
-- Name: document_chunks fk_document_chunks_kg_graph; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_chunks
    ADD CONSTRAINT fk_document_chunks_kg_graph FOREIGN KEY (kg_graph_id) REFERENCES public.kg_graphs(id) ON DELETE SET NULL;


--
-- Name: interaction_answers interaction_answers_msg_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interaction_answers
    ADD CONSTRAINT interaction_answers_msg_id_fkey FOREIGN KEY (msg_id) REFERENCES public.interaction_messages(msg_id);


--
-- Name: interaction_answers interaction_answers_stu_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interaction_answers
    ADD CONSTRAINT interaction_answers_stu_id_fkey FOREIGN KEY (stu_id) REFERENCES public.students(stu_id);


--
-- Name: interaction_answers interaction_answers_tea_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interaction_answers
    ADD CONSTRAINT interaction_answers_tea_id_fkey FOREIGN KEY (tea_id) REFERENCES public.teachers(tea_id);


--
-- Name: interaction_messages interaction_messages_stu_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.interaction_messages
    ADD CONSTRAINT interaction_messages_stu_id_fkey FOREIGN KEY (stu_id) REFERENCES public.students(stu_id);


--
-- Name: questions questions_course_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.questions
    ADD CONSTRAINT questions_course_id_fkey FOREIGN KEY (course_id) REFERENCES public.courses(course_id);


--
-- Name: questions questions_kg_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.questions
    ADD CONSTRAINT questions_kg_id_fkey FOREIGN KEY (kg_id) REFERENCES public.kg_graphs(id);


--
-- Name: student_course_mastery student_course_mastery_course_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.student_course_mastery
    ADD CONSTRAINT student_course_mastery_course_id_fkey FOREIGN KEY (course_id) REFERENCES public.courses(course_id);


--
-- Name: student_course_mastery student_course_mastery_stu_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.student_course_mastery
    ADD CONSTRAINT student_course_mastery_stu_id_fkey FOREIGN KEY (stu_id) REFERENCES public.students(stu_id);


--
-- Name: student_knowledge_mastery student_knowledge_mastery_course_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.student_knowledge_mastery
    ADD CONSTRAINT student_knowledge_mastery_course_id_fkey FOREIGN KEY (course_id) REFERENCES public.courses(course_id);


--
-- Name: student_knowledge_mastery student_knowledge_mastery_kg_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.student_knowledge_mastery
    ADD CONSTRAINT student_knowledge_mastery_kg_id_fkey FOREIGN KEY (kg_id) REFERENCES public.kg_graphs(id);


--
-- Name: student_knowledge_mastery student_knowledge_mastery_stu_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.student_knowledge_mastery
    ADD CONSTRAINT student_knowledge_mastery_stu_id_fkey FOREIGN KEY (stu_id) REFERENCES public.students(stu_id);


--
-- Name: students students_class_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.students
    ADD CONSTRAINT students_class_id_fkey FOREIGN KEY (class_id) REFERENCES public.classes(class_id);


--
-- Name: teacher_class teacher_class_class_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.teacher_class
    ADD CONSTRAINT teacher_class_class_id_fkey FOREIGN KEY (class_id) REFERENCES public.classes(class_id);


--
-- Name: teacher_class teacher_class_tea_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.teacher_class
    ADD CONSTRAINT teacher_class_tea_id_fkey FOREIGN KEY (tea_id) REFERENCES public.teachers(tea_id);


--
-- Name: teacher_course teacher_course_course_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.teacher_course
    ADD CONSTRAINT teacher_course_course_id_fkey FOREIGN KEY (course_id) REFERENCES public.courses(course_id);


--
-- Name: teacher_course teacher_course_tea_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.teacher_course
    ADD CONSTRAINT teacher_course_tea_id_fkey FOREIGN KEY (tea_id) REFERENCES public.teachers(tea_id);


--
-- PostgreSQL database dump complete
--

\unrestrict XtB5xELKWzYxm9cDNkUDRfnv8tdQotgZVGDKwO6DbwQlwhGZvCg4uw8nlwWzlLk

