import os
import re
import json
import logging
from typing import List, Dict, Any, Optional
import time

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def clean_text(text: str) -> str:
    """
    Cleans text by handling hyphenated words across lines, reducing multiple spaces,
    and stripping leading/trailing whitespace.
    """
    if text is None:
        return ""
    
    text = re.sub(r'(\w+)-\n(\w+)', r'\1\2', text) 
    text = re.sub(r'\s{2,}', ' ', text) 
    text = text.replace('  ', ' ') 
    return text.strip()

def extract_list_items(text_block: str) -> List[str]:
    """
    Extracts bulleted/numbered list items from a text block.
    Supports various markers (digits with dot, hyphen, asterisk) and multi-line items.
    """
    if not text_block:
        return []
    items = []
    list_item_pattern = re.compile(
        r'^\s*(?P<marker>(?:\d+\.|\-|\*))\s*(?P<content>.*?)(?=\n\s*(?:\d+\.|\-|\*)|(?:\n{2,})|\Z)',
        re.DOTALL | re.MULTILINE
    )
    matches = list(list_item_pattern.finditer(text_block + "\n\n\n")) 
    
    for match in matches:
        item_content = match.group('content')
        items.append(clean_text(item_content))
    return [item for item in items if item] 

def extract_key_value_pairs_from_text(text_block: str) -> List[Dict[str, str]]:
    """
    Extracts key-value pairs (e.g., for vocabulary) from a text block.
    Assumes keys are usually alpha characters, followed by a colon or hyphen, then value.
    """
    if not text_block:
        return []
    pairs = []
    key_value_pattern = re.compile(
        r'^\s*(?P<key>[A-Za-z\s\-\.\']{2,}?)\s*[:\-]\s*(?P<value>.*?)(?=\n\s*[A-Za-z\s\-\.\']{2,}?\s*[:\-]|(?:\n{2,})|\Z)',
        re.DOTALL | re.MULTILINE
    )
 
    matches = key_value_pattern.finditer(text_block + "\n\n") 
    for match in matches:
        pairs.append({"term": clean_text(match.group('key')), "definition": clean_text(match.group('value'))})
    return pairs

def extract_questions_from_text(text_block: str) -> List[str]:
    """
    Extracts questions from a text block.
    Prioritizes 'Qx.' format, then falls back to numbered/bulleted lists.
    """
    if not text_block:
        return []
    questions = []
 
    q_pattern = re.compile(r'^(Q\d+\.\s*.+?)(?=\nQ\d+\.|\n\d+\.|\Z)', re.DOTALL | re.MULTILINE)
    q_matches = q_pattern.findall(text_block + "\nQ")
    if q_matches:
        for match in q_matches:
            questions.append(clean_text(match))
        return [q for q in questions if q]

    list_questions_pattern = re.compile(r'^\s*(\d+\.\s*.+?)(?=\n\s*\d+\.|\n\n|\Z)', re.DOTALL | re.MULTILINE)
    if list(list_questions_pattern.finditer(text_block + "\n\n")): 
        list_questions = extract_list_items(text_block) 
        return [q for q in list_questions if q]
    
    return []

def extract_table_data(table: Dict[str, Any]) -> List[List[str]]: 
    """
    Extracts data from a Document Intelligence table dictionary into a list of lists 
    (representing rows and columns). Handles tables with invalid structure.
    """
    table_data = []
    cells = table.get("cells", [])
    if not cells: 
        logger.warning("Table has no cells. Skipping table data extraction.")
        return table_data

    # Filter out cells with invalid indices
    valid_cells = [c for c in cells if c.get("row_index") is not None and c.get("column_index") is not None]
    
    if not valid_cells:
        logger.warning("No cells with valid row/column indices found. Skipping table data extraction.")
        return table_data

    try:
        max_row = max(c.get("row_index", -1) for c in valid_cells)
        max_col = max(c.get("column_index", -1) for c in valid_cells)

        if max_row < 0 or max_col < 0: 
            logger.warning(f"Invalid table structure: max_row={max_row}, max_col={max_col}. Skipping table data extraction.")
            return table_data
        
        # Create grid and populate with cell content
        grid = [['' for _ in range(max_col + 1)] for _ in range(max_row + 1)]
        
        for cell in valid_cells:
            row_idx = cell.get("row_index")
            col_idx = cell.get("column_index")
            content = cell.get("content", "")
            if (row_idx is not None and col_idx is not None and 
                0 <= row_idx <= max_row and 0 <= col_idx <= max_col):
                grid[row_idx][col_idx] = clean_text(content)
        
        # Remove empty rows and columns if needed
        non_empty_rows = []
        for row in grid:
            if any(cell.strip() for cell in row):
                non_empty_rows.append(row)
        
        table_data = non_empty_rows
        
    except Exception as e:
        logger.error(f"Error extracting table data: {e}")
        return []
    
    return table_data

def restructure_document_to_desired_format(
    analyze_result: Dict[str, Any], 
    file_name: str,
    sp_id: str 
) -> Dict[str, Any]: 
    """
    Restructures the raw analysis result from Document Intelligence into a
    section-based document structure optimized for search.
    
    Args:
        analyze_result (Dict[str, Any]): The analysis result from Document Intelligence SDK,
                                         converted to a dictionary.
        file_name (str): The original file name of the document (e.g., 'example.pptx').
        sp_id (str): The SharePoint ID of the document for unique ID generation.

    Returns:
        Dict[str, Any]: A dictionary representing the restructured document,
                        with a 'content_sections' list.
    """
    restructured_doc = {
        "document_id": os.path.splitext(file_name)[0], 
        "file_name": file_name, 
        "sp_id": sp_id, 
        "content_sections": []
    }

    slides_data = [] 
    if not analyze_result.get("paragraphs"):
        logger.warning(f"No paragraphs found in document analysis result for '{file_name}'. Skipping restructuring.")
        return restructured_doc

    try:
        page_content_map: Dict[int, Dict[str, Any]] = {}
        
        for paragraph in analyze_result.get("paragraphs", []):
            if paragraph.get("boundingRegions") and len(paragraph["boundingRegions"]) > 0:
                page_number = paragraph["boundingRegions"][0].get("pageNumber")
                if page_number is not None:
                    if page_number not in page_content_map:
                        page_content_map[page_number] = {
                            "text_content": "",
                            "tables": [],
                            "title": None,
                            "raw_text_content": ""
                        }
                    
                    content = paragraph.get("content", "")
                    page_content_map[page_number]["raw_text_content"] += " " + content

                    if paragraph.get("role") in ["title", "pageHeader", "sectionHeading"]:
                        if page_content_map[page_number]["title"] is None:
                            page_content_map[page_number]["title"] = clean_text(content)
                        else:
                            page_content_map[page_number]["title"] += " " + clean_text(content)
                    else:
                        page_content_map[page_number]["text_content"] += " " + clean_text(content)

        for table in analyze_result.get("tables", []):
            if table.get("boundingRegions") and len(table["boundingRegions"]) > 0:
                page_number = table["boundingRegions"][0].get("pageNumber")
                if page_number is not None:
                    if page_number not in page_content_map:
                        page_content_map[page_number] = {
                            "text_content": "",
                            "tables": [],
                            "title": None,
                            "raw_text_content": ""
                        }
                    page_content_map[page_number]["tables"].append(table)
        
        for page_num, page_data in sorted(page_content_map.items()):
            
            section_title = page_data.get("title", "") or ""
            temp_full_text = page_data.get("text_content", "").strip()
            
            section_id = f"{restructured_doc['document_id']}_{page_num}"
            
            section_doc: Dict[str, Any] = {
                "id": section_id,
                "document_id": restructured_doc["document_id"],
                "sp_id": sp_id,
                "slide_number": page_num,
                "section_title": section_title,
                "last_modified": time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
            }

            current_page_tables = page_data.get("tables", [])
            extracted_structured_tables = []
            
            for table_obj in current_page_tables:
                table_data = extract_table_data(table_obj)
                if table_data:
                    extracted_structured_tables.append(table_data)
                    for row in table_data:
                        for cell_content in row:
                             temp_full_text = temp_full_text.replace(cell_content, '', 1).strip()
            
            # NOTE: DO NOT use json.dumps here. Keep it as a list of lists.
            # The indexing script will handle the final formatting.
            if extracted_structured_tables:
                section_doc["tables"] = extracted_structured_tables

            if section_title:
                if "LEARNING OBJECTIVES" in section_title.upper():
                    extracted_items = extract_list_items(temp_full_text)
                    if extracted_items:
                        section_doc["learning_objective"] = extracted_items
                        for item in extracted_items:
                            temp_full_text = temp_full_text.replace(item, '', 1).strip()
                elif "VOCABULARY" in section_title.upper():
                    extracted_vocab = extract_key_value_pairs_from_text(temp_full_text)
                    if extracted_vocab:
                        section_doc["vocabulary"] = extracted_vocab
                        for item_dict in extracted_vocab:
                            try:
                                combined_text = f"{item_dict['term']}:{item_dict['definition']}"
                                if combined_text in temp_full_text:
                                    temp_full_text = temp_full_text.replace(combined_text, '', 1)
                                else:
                                    temp_full_text = temp_full_text.replace(item_dict['term'], '', 1).replace(item_dict['definition'], '', 1).strip()
                            except Exception as e:
                                logger.error(f"Error replacing vocabulary term/def: {e} for term: '{item_dict['term']}', def: '{item_dict['definition']}'")
                                pass
                elif "SUCCESS CRITERIA" in section_title.upper():
                    extracted_items = extract_list_items(temp_full_text)
                    if extracted_items:
                        section_doc["criteria"] = extracted_items
                        for item in extracted_items:
                            temp_full_text = temp_full_text.replace(item, '', 1).strip()
                elif "BIG QUESTION" in section_title.upper():
                    question_match = re.search(r"(?i)(What is a Big Question|Big Question\?)\s*(.+)", temp_full_text)
                    if question_match:
                        section_doc["big_question"] = clean_text(question_match.group(2))
                        temp_full_text = temp_full_text.replace(question_match.group(0), '', 1).strip()
                elif "EVALUATION" in section_title.upper() or "SUMMARY" in section_title.upper():
                    section_doc["summary"] = clean_text(temp_full_text)
                    temp_full_text = ""
                elif "REFLECTION" in section_title.upper():
                    section_doc["reflection_notes"] = clean_text(temp_full_text)
                    temp_full_text = ""
                elif "CHALLENGE" in section_title.upper() and ("PROMPT" in section_title.upper() or "ANSWER" in section_title.upper()):
                    challenge_match = re.search(r"(?i)Challenge Prompt:(.+?)(?=Challenge Answer:|\Z)", temp_full_text, re.DOTALL)
                    answer_match = re.search(r"(?i)Challenge Answer:(.+)", temp_full_text, re.DOTALL)
                    if challenge_match:
                        section_doc["challenge_prompt"] = clean_text(challenge_match.group(1))
                        temp_full_text = temp_full_text.replace(challenge_match.group(0), '', 1).strip()
                    if answer_match:
                        section_doc["challenge_answer"] = clean_text(answer_match.group(1))
                        temp_full_text = temp_full_text.replace(answer_match.group(0), '', 1).strip()
                elif "DATE" in section_title.upper():
                    date_match = re.search(r"\b\d{1,2}(st|nd|rd|th)?\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\s+\d{4}\b", section_title, re.IGNORECASE)
                    if date_match:
                        section_doc["date"] = date_match.group(0)

            if not section_doc.get("learning_objective") and "Learning Objectives" in temp_full_text:
                lo_match = re.search(r"(?i)Learning Objectives:?\s*(.+?)(?=Success Criteria:|Big Question:|\Z)", temp_full_text, re.DOTALL)
                if lo_match:
                    section_doc["learning_objective"] = extract_list_items(lo_match.group(1))
                    temp_full_text = temp_full_text.replace(lo_match.group(0), '', 1).strip()
            
            if not section_doc.get("criteria") and "Success Criteria" in temp_full_text:
                sc_match = re.search(r"(?i)Success Criteria:?\s*(.+?)(?=Learning Objectives:|Big Question:|\Z)", temp_full_text, re.DOTALL)
                if sc_match:
                    section_doc["criteria"] = extract_list_items(sc_match.group(1))
                    temp_full_text = temp_full_text.replace(sc_match.group(0), '', 1).strip()
            
            if not section_doc.get("vocabulary") and "Vocabulary" in temp_full_text:
                vocab_match = re.search(r"(?i)Vocabulary:?\s*(.+?)(?=Learning Objectives:|Success Criteria:|Big Question:|\Z)", temp_full_text, re.DOTALL)
                if vocab_match:
                    found_vocab = extract_key_value_pairs_from_text(vocab_match.group(1))
                    if found_vocab:
                        section_doc["vocabulary"] = found_vocab
                        for item_dict in found_vocab:
                            try:
                                combined_text = f"{item_dict['term']}:{item_dict['definition']}"
                                if combined_text in vocab_match.group(1):
                                    temp_full_text = temp_full_text.replace(combined_text, '', 1)
                                else:
                                    temp_full_text = temp_full_text.replace(item_dict['term'], '', 1).replace(item_dict['definition'], '', 1).strip()
                            except:
                                pass
            
            if not section_doc.get("big_question") and "Big Question" in temp_full_text:
                big_q_match = re.search(r"(?i)Big Question:?\s*(.+)", temp_full_text, re.DOTALL)
                if big_q_match:
                    section_doc["big_question"] = clean_text(big_q_match.group(1))
                    temp_full_text = temp_full_text.replace(big_q_match.group(0), '', 1).strip()
            
            if not section_doc.get("questions"):
                extracted_questions = extract_questions_from_text(temp_full_text)
                if extracted_questions:
                    section_doc["questions"] = extracted_questions
                    for question in extracted_questions:
                        temp_full_text = temp_full_text.replace(question, '', 1).strip()

            if not section_doc.get("answers"):
                answers_match = re.search(r"(?i)Answers:?\s*(.+)", temp_full_text, re.DOTALL)
                if answers_match:
                    extracted_answers = extract_list_items(answers_match.group(1))
                    if extracted_answers:
                        section_doc["answers"] = extracted_answers
                        for answer in extracted_answers:
                            temp_full_text = temp_full_text.replace(answer, '', 1).strip()
            
            if not section_doc.get("challenge"):
                challenge_match = re.search(r"(?i)Challenge:?\s*(.+)", temp_full_text, re.DOTALL)
                if challenge_match:
                    section_doc["challenge"] = clean_text(challenge_match.group(1))
                    temp_full_text = temp_full_text.replace(challenge_match.group(0), '', 1).strip()
            
            if "HPL ACPS & VAAS" in section_title.upper():
                
                skills_section_match = re.search(r"(?i)(Meta-thinking:.+?)(?=Which HPL skills have you used this lesson and how\?|Cultural Identity Link:|Meaningful connections:|\Z)", temp_full_text, re.DOTALL)
                if skills_section_match:
                    skills_text = skills_section_match.group(1)
                    skills_list = [clean_text(s.strip()) for s in re.split(r'\n(?=[A-Za-z]+\-thinking:|[A-Za-z]+: as students)', skills_text) if s.strip()]
                    final_skills = []
                    for skill_phrase in skills_list:
                        sentences = re.split(r'(?<=[.!?])\s+', skill_phrase)
                        final_skills.extend([s.strip() for s in sentences if s.strip()])
                    if final_skills:
                        section_doc["hpl_skills"] = final_skills
                    temp_full_text = temp_full_text.replace(skills_text, '', 1).strip()

                cultural_link_match = re.search(r"(?i)Cultural Identity Link:\s*(.+?)(?=Meaningful connections:|\Z)", temp_full_text, re.DOTALL)
                if cultural_link_match:
                    section_doc["cultural_link"] = clean_text(cultural_link_match.group(1))
                    temp_full_text = temp_full_text.replace(cultural_link_match.group(0), '', 1).strip()
                    
                meaningful_connections_match = re.search(r"(?i)Meaningful connections:\s*(.+)", temp_full_text, re.DOTALL)
                if meaningful_connections_match:
                    section_doc["meaningful_connections"] = clean_text(meaningful_connections_match.group(1))
                    temp_full_text = temp_full_text.replace(meaningful_connections_match.group(0), '', 1).strip()
                    
            temp_full_text = re.sub(r"This resource has been created by ALDAR for its schools.*?© ALDAR Properties PJSC", "", temp_full_text, flags=re.IGNORECASE|re.DOTALL)
            temp_full_text = re.sub(r"www\.aldaracademy\.com", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = re.sub(r"White Rose MATHS|White Rose Education \d{4}", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = re.sub(r"Metathinking Falcon|Analysing Owl|Realising Ant|Linking Spider|Creating Camel|Empathetic Dolphin|Hard-working Beaver", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = re.sub(r"Which HPL character have you used in this lesson\?\nWhich HPL skills have you used this lesson and how\?", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = re.sub(r"Remember to self-assess your learning against the success criteria\.", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = re.sub(r"Visual Keys\s*Higher order thinking question\s*timer/fluency\s*Collaboration\s*Creativity\s*Communication\s*Courage\s*Critical thinking\s*Talk to your partner\s*Assessment for learning", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = clean_text(temp_full_text)

            section_doc["content"] = temp_full_text.strip()  

            slides_data.append(section_doc)

    except (KeyError, IndexError, TypeError) as e:
        logger.error(f"Error during restructuring for file '{file_name}': {e}. Analyze result might be in an unexpected format or has a corrupt section. Continuing with other sections if possible.")
        logger.error(f"Full traceback:\n", exc_info=True)

    for doc in slides_data:
        restructured_doc["content_sections"].append(doc)
    
    return restructured_doc