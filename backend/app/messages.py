"""Every error and exception message in the backend, defined once.

Sentence case, no trailing period. Templates take named fields through ``str.format``.
"""

NOT_FOUND = "{resource} {item_id} not found"
LECTURE_NOT_IN_COURSE = "Lecture {lecture_id} not found in course {course_id}"
LINKED_LECTURE_NOT_IN_COURSE = "Lecture {lecture_id} is not part of course {course_id}"
FILE_TOO_LARGE = "File is larger than {megabytes} MB"
TRANSCRIPT_DUPLICATE = "This transcript is already imported"
MATERIAL_DUPLICATE = "This document is already uploaded"
QUEUE_FULL = "Job queue is full, try again soon"
RATE_LIMIT_AI_CALLS = (
    "Resource exhausted: hourly AI limit ({limit} calls per hour) reached. Try again later"
)
RATE_LIMIT_SUMMARIES = (
    "Resource exhausted: hourly lecture summary limit ({limit} summaries per hour) reached."
    " Try again later"
)
JOB_ACTIVE = "A job of this kind is already in progress for this course"
JOB_ACTIVE_QUESTION = "A question in this course is still in progress"
JOB_ACTIVE_TEMPLATE = "Template extraction for this course is already in progress"
JOB_ACTIVE_MOCK_EXAM = "A mock exam for this course is already being generated"
JOB_ACTIVE_LECTURE_ANALYSIS = "This lecture is already being analyzed"
JOB_ACTIVE_PRACTICE = "Practice questions for this course are already being generated"
AI_UNAVAILABLE = "AI service unavailable"

# AI service client
AI_HEALTH_FAILED = "AI service health check failed: {error!r}"
AI_VALIDATION_FAILED = "AI service validation failed: {detail}"
AI_RUN_FAILED = "AI service run failed: {detail}"
AI_RETURNED_STATUS = "AI service returned {code}"
AI_UNREACHABLE = "AI service unreachable: {error!r}"
AI_EVENT_BROKE_CONTRACT = "AI service event broke the contract"
AI_STREAM_WITHOUT_RESULT = "AI service stream ended without a result"
AI_REPLY_COUNT = "AI service reply does not have one item per request item"
AI_ROUTE_BODY_MISMATCH = "{route} {path} takes {expected}, not {sent}"
AI_LIVE_MODE_UNAVAILABLE = "Live AI mode needs an OpenRouter API key on the AI service"
NON_FINITE_VECTOR = "Embedding vector contains non-finite values after float32 conversion"

# Transcript import (shown as 415/422 details)
TRANSCRIPT_FORMATS = "Supported formats: .md (Kitzur), .json (Zoom), .vtt, .txt"
NOT_UTF8 = "File is not UTF-8 text"
KITZUR_NO_BLOCKS = "No '**[HH:MM:SS] name:** text' blocks found"
TRANSCRIPT_EMPTY = "The file contains no transcript text"
TRANSCRIPT_TOO_LONG = "Transcript is longer than {limit} characters"
INVALID_TIMESTAMP = "Invalid timestamp: {value!r}"
VTT_NO_HEADER = "Missing WEBVTT header"
VTT_NO_CUES = "No cues found"
INVALID_JSON = "Invalid JSON: {reason}"
ZOOM_NO_TRANSCRIPT = "JSON has no result.transcriptList"

# Lecture import from a link (shown as details next to a LinkImportReason)
LINK_INVALID = "Not a link to a single YouTube video"
LINK_VIDEO_UNAVAILABLE = "The video is private, removed or restricted"
LINK_NO_CAPTIONS = "The video has no captions"
LINK_BLOCKED = "YouTube blocked the request from this server"
LINK_FETCH_FAILED = "Could not reach YouTube"

# Job payloads and models (shown in 422 validation errors)
SUPPORTED_ANSWER_SHAPE = "A supported answer has text, citations and no general answer"
UNSUPPORTED_ANSWER_SHAPE = "An unsupported answer has only a general answer"
UNSAVED_ROW = "{what} has no id; flush it first"
NAIVE_DATETIME = "UTCDateTime requires a timezone-aware datetime"
FIELD_NOT_NULL = "{name} cannot be null"

# Course materials (shown as 415/422 details)
PDF_PASSWORD = "The PDF is password protected"
PDF_UNREADABLE = "The PDF cannot be read: {reason}"
PDF_NO_TEXT = "The PDF has no text layer (scanned?). Upload a text PDF or a .txt file"
FILE_EMPTY = "The file is empty"
MATERIAL_FORMATS = "Supported formats: .pdf, .txt, .md"
MATERIAL_TOO_LONG = "Text is longer than {limit} characters"
EXAM_META_ONLY_FOR_PAST_EXAM = "Only a past exam has an exam year and term"

# Exam templates (shown as 404/422 details)
TEMPLATE_NOT_FOUND = "Course {course_id} has no exam template"
TEMPLATE_NEEDS_PAST_EXAM = "Upload a past exam to this course before extracting a template"

# Job queue internals (logged, not shown to users)
QUEUE_FULL_INTERNAL = "Job queue is full"
COURSE_JOB_ACTIVE = "Course {course_id} already has an active {kind} job"
LECTURE_JOB_ACTIVE = "Lecture {lecture_id} already has an active {kind} job"
CLAIMED_ROW_UNSAVED = "Claimed job row has no id or start time"
LEASE_LOST = "Lost lease on job {job_id}"
COMPLETION_WITHOUT_FINAL = "Job {job_id} completed without a final event"

# Job pipelines (stored as the failed job's error)
JOB_TIMED_OUT = "Job timed out"
AI_INVALID_OUTPUT = "AI service returned invalid output"
AI_NO_RESULT = "AI stream ended without a result"
GENERAL_FALLBACK_EMPTY = "General fallback returned no text"
QUESTION_JOB_NO_COURSE = "Lecture question job has no course"
TEMPLATE_JOB_NO_COURSE = "Template extraction job has no course"
UNSUPPORTED_NO_FALLBACK = "Unsupported answer missing general fallback"
SUPPORTED_NEEDS_CITATIONS = "Supported answer needs text and 1 to {limit} citations"
UNKNOWN_SEGMENT = "Citation references unknown segment {ref!r}"
NO_GROUNDED_QUOTE = "No citation quote appears in its excerpt"

# Practice questions and graded attempts (shown as 422 details)
SHARED_QUESTION_NOT_IN_COURSE = "Question {question_id} is not part of course {course_id}"
SHARED_STIMULUS_CLASH = "Stimulus ids {ids} are already used by the shared question"
DUPLICATE_ANSWERS = "Each part is answered once: {ids}"
UNKNOWN_PART = "Question has no answerable part {part_id!r}"
WRONG_ANSWER_TYPE = "Part {part_id!r} is answered as {expected}, not {got}"
CHOICE_OUT_OF_RANGE = "Part {part_id!r} has no option {index}"
NUMBER_INVALID = "Part {part_id!r} expects a finite number, got {value!r}"
SEQUENCE_EMPTY = "Part {part_id!r} expects at least one item"
SEQUENCE_UNCLEAR = (
    "Part {part_id!r} expects items separated by commas or spaces, without dashes, got {value!r}"
)
EDGE_INVALID = "Part {part_id!r} expects edges like A-B or (A,B), got {value!r}"
UNKNOWN_RUBRIC_ITEMS = "Part {part_id!r} has no rubric items {ids}"
DUPLICATE_TICKS = "Part {part_id!r} ticks a rubric item twice"

# Solvers (stage 3.6, raised as SolverInputError)
UNKNOWN_VERTEX = "Vertex {vertex!r} is not in the graph"
DUPLICATE_NODE = "Node {item_id!r} appears more than once"
EMPTY_NODE = "Every node needs a non-empty name"
NAME_TOO_LONG = "Name {name!r} is longer than {limit} characters"
NON_FINITE_WEIGHT = "Edge {u!r}-{v!r} has a weight that is not a finite number"
NON_FINITE_RESULT = "The result is too large to be a finite number"
KEY_OUT_OF_BOUNDS = "The answer does not fit its key format: {reason}"
TOO_MANY_NODES = "A graph has at most {limit} nodes, got {count}"
TOO_MANY_EDGES = "A graph has at most {limit} edges, got {count}"
CAPACITY_NOT_INT = "Capacity must be a whole number, got {capacity!r}"
NEGATIVE_CAPACITY = "Capacity must be zero or more, got {capacity}"
CAPACITY_TOO_LARGE = "Capacity is at most {limit}, got {count}"
TOO_MANY_ITEMS = "A knapsack has at most {limit} items, got {count}"
TABLE_TOO_LARGE = "The knapsack table has at most {limit} cells, got {count}"
EMPTY_ITEM_ID = "Every item needs a non-empty id"
DUPLICATE_ITEM_ID = "Item id {item_id!r} appears more than once"
NEGATIVE_WEIGHT = "Item {item_id!r} has a negative weight {weight}"
NEGATIVE_VALUE = "Item {item_id!r} has a negative value {value}"
EMPTY_PATTERN = "The pattern is empty"
PATTERN_TOO_LONG = "The pattern has at most {limit} characters, got {count}"
DIRECTED_GRAPH = "This solver needs an undirected graph"
SELF_LOOP = "Edge {u!r}-{v!r} is a self-loop"
PARALLEL_EDGE = "Edge {u!r}-{v!r} appears more than once"
DISCONNECTED = "The graph is not connected"
SAME_ENDPOINTS = "The variable edge needs two different vertices, got {vertex!r} twice"
EMPTY_VARIABLE = "The variable edge needs a non-empty weight name"
EMPTY_ALPHABET = "Huffman coding needs at least one symbol"
TOO_MANY_SYMBOLS = "Huffman coding takes at most {limit} symbols, got {count}"
EMPTY_SYMBOL = "Every symbol needs a non-empty name"
DUPLICATE_SYMBOL = "Symbol {item_id!r} appears more than once"
NON_POSITIVE_FREQUENCY = "Symbol {symbol!r} needs a positive frequency, got {frequency}"
UNKNOWN_SYMBOL = "Symbol {symbol!r} has no code"
DUPLICATE_NEIGHBOR = "Node {vertex!r} lists neighbour {neighbor!r} more than once"
ASYMMETRIC_NEIGHBORS = "Undirected graph lists {u!r} -> {v!r} but not {v!r} -> {u!r}"

# Mock exam verification (stage 3.8a, raised as ExamSolverError and sent back as retry feedback)
STIMULUS_INVALID = "Solver bundle {bundle!r} does not draw as a valid stimulus: {reason}"
STIMULUS_SELF_LOOP = "Solver bundle {bundle!r} lists a self-loop at {node!r}, which cannot be drawn"
STIMULUS_UNSORTED_NEIGHBORS = (
    "Solver bundle {bundle!r} lists the neighbours of {node!r} out of order; list every"
    " neighbour list alphabetically, because the drawn graph cannot show a scan order"
)
SOLVER_WRONG_BUNDLE = "Solver {solver} needs a {expected} bundle, got {got}"
SOLVER_REJECTED_INPUT = "Solver {solver} rejected its bundle: {reason}"
SOLVER_TIE = "Solver {solver} found more than one optimal answer; change the instance"
SOLVER_NO_ANSWER = "Solver {solver} has no answer for this instance; change the instance"
SOLVER_BRIDGE = "The variable edge is a bridge, so {solver} has no finite threshold"
SOLVER_PART_MISSING = "Template part {part_id!r} ({solver}) has no answerable part in the draft"
SOLVER_PART_NOT_FINAL = "Part {part_id!r} ({solver}) needs a final answer with a final_key"
SOLVER_PART_NO_BUNDLE = "Part {part_id!r} ({solver}) has no entry in part_solvers"
SOLVER_BUNDLE_NOT_SHOWN = (
    "Part {part_id!r} is solved on bundle {bundle!r}, which neither it nor its parent part shows"
)
SOLVER_ENTRY_WITHOUT_SOLVER = (
    "part_solvers names parts {ids}, which have no solver; remove those entries"
)
SOLVER_BUNDLE_UNUSED = "Solver bundles {ids} are not used by any solver part; remove them"
SOLVER_PART_FAILED = "Part {part_id!r}: {reason}"
SOLVER_KEY_MISMATCH = (
    "Part {part_id!r}: the final_key does not match the {solver} answer for bundle {bundle!r}"
)

# Mock exam generation (stage 3.8a). Question texts are sent back to the AI as retry feedback.
MOCK_EXAM_JOB_NO_COURSE = "Mock exam job has no course"
MOCK_EXAM_NEEDS_TEMPLATE = "Confirm this course's exam template before generating a mock exam"
MOCK_EXAM_TOO_FEW_QUESTIONS = (
    "Only {saved} of {total} questions passed verification; at least {required} are needed"
)
QUESTION_CHOOSE_K_MISMATCH = "choose_k must be {expected}, got {got}"
QUESTION_PARTS_MISMATCH = "Parts must be exactly {expected} (sub-parts in brackets), got {got}"
QUESTION_PART_TYPE_MISMATCH = (
    "Part {part_id!r} must be answered as {answer_type} with final format {final_format}"
)
QUESTION_PART_POINTS_MISMATCH = "Part {part_id!r} must be worth {expected} points, got {got}"
QUESTION_RUBRIC_SIZE = "Rubric part {part_id!r} needs {low} to {high} rubric items, got {count}"
QUESTION_STIMULUS_CLASH_PARENT = "Stimulus ids {ids} are already used by the shared parent question"
QUESTION_NOT_GROUNDED = "No part cites a quote that appears word for word in its lecture excerpt"
QUESTION_COPIED = (
    "The question repeats a past exam too closely ({overlap:.0%} of its 5-word phrases);"
    " write a new variant"
)
QUESTION_DOUBLE_SOLVE_MISMATCH = (
    "An independent solver disagreed with the keys of parts {ids}; fix those keys or parts"
)
QUESTION_DOUBLE_SOLVE_FAILED = (
    "An independent solver could not answer parts {ids}; make them answerable from the question"
)
QUESTION_NO_PARTS_LEFT = "Every part of the question failed the independent solve"
QUESTION_SKIPPED_PARENT = (
    "Question {question_id!r} shares stimuli with {parent!r}, which was dropped"
)
QUESTION_DROPPED_DETAIL = "Dropped after {attempts} attempts: {reason}"
QUESTION_NOT_WRITTEN_OUTAGE = "Not written: the AI service stopped responding"
QUESTION_NOT_WRITTEN_TIMEOUT = "Not written: the job reached its time limit"
PART_DROPPED_DETAIL = "Part {part_id!r} was dropped: an independent solver did not confirm its key"
CAP_ADJUSTED_DETAIL = (
    "The cap was lowered from {old} to {new} points because questions or parts were dropped"
)

# Mock exams and their attempts (shown as 404/409/422 details)
MOCK_EXAM_ATTEMPT_SUBMITTED = "This attempt is already submitted"
MOCK_EXAM_ATTEMPT_IN_PROGRESS = "Submit the attempt before ticking rubric items"
MOCK_EXAM_UNKNOWN_QUESTION = "Mock exam {exam_id} has no question {question_id}"
PRACTICE_TOO_MANY_STIMULI = (
    "This part shows {count} stimuli; a practice question holds at most {limit}"
)
MOCK_EXAM_UNKNOWN_PART = "Question {question_id} has no top-level part {part_id!r}"

# Lecture analysis (stage 3.10a): shown as 422 details or stored as the failed job's error
LECTURE_NO_SEGMENTS = "Lecture {lecture_id} has no transcript to analyze"
LECTURE_JOB_NO_LECTURE = "Lecture {lecture_id} no longer exists"
NO_LECTURES_TO_PRACTICE = "Course {course_id} has no lecture transcript to practice from"
LECTURE_TOO_LONG = "The lecture needs {chunks} summary chunks; at most {limit} are supported"
CARDS_NOT_GROUNDED = "No practice card is valid and quotes its transcript segment word for word"
SEED_ANALYSIS_UNGROUNDED = (
    "Seed analysis of {lecture!r} has an item that does not match its transcript segment"
)
