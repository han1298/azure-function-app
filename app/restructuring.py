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
    # Remove hyphens at the end of lines if the next line starts with a word char
    text = re.sub(r'(\w+)-\n(\w+)', r'\1\2', text) 
    # Replace multiple whitespace characters with a single space
    text = re.sub(r'\s{2,}', ' ', text) 
    # Remove any double spaces that might remain after the above operations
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
    # Pattern to match: start of line, optional whitespace, a marker (1. or - or *), 
    # whitespace, capture content, then lookahead for next marker, newlines, or end of string.
    list_item_pattern = re.compile(
        r'^\s*(?P<marker>(?:\d+\.|\-|\*))\s*(?P<content>.*?)(?=\n\s*(?:\d+\.|\-|\*)|(?:\n{2,})|\Z)',
        re.DOTALL | re.MULTILINE
    )
    # Add extra newlines to ensure the last item is captured by the lookahead
    matches = list_item_pattern.finditer(text_block + "\n\n\n") 
    
    for match in matches:
        item_content = match.group('content')
        items.append(clean_text(item_content))
    # Filter out any empty strings that might result from cleaning
    return [item for item in items if item] 

def extract_key_value_pairs_from_text(text_block: str) -> List[Dict[str, str]]:
    """
    Extracts key-value pairs (e.g., for vocabulary) from a text block.
    Assumes keys are usually alpha characters, followed by a colon or hyphen, then value.
    """
    if not text_block:
        return []
    pairs = []
    # Pattern: start of line, optional whitespace, capture key, then colon/hyphen,
    # capture value, then lookahead for next key-value pair or end of block.
    key_value_pattern = re.compile(
        r'^\s*(?P<key>[A-Za-z\s\-\.\']{2,}?)\s*[:\-]\s*(?P<value>.*?)(?=\n\s*[A-Za-z\s\-\.\']{2,}?\s*[:\-]|(?:\n{2,})|\Z)',
        re.DOTALL | re.MULTILINE
    )
    # Add extra newlines to ensure the last pair is captured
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
    # Pattern for "Qx. " type questions
    q_pattern = re.compile(r'^(Q\d+\.\s*.+?)(?=\nQ\d+\.|\n\d+\.|\Z)', re.DOTALL | re.MULTILINE)
    q_matches = q_pattern.findall(text_block + "\nQ") # Add suffix to ensure last match

    if q_matches:
        for match in q_matches:
            questions.append(clean_text(match))
        return [q for q in questions if q]

    # Fallback to general list item extraction if Qx. pattern not found
    list_questions_pattern = re.compile(r'^\s*(\d+\.\s*.+?)(?=\n\s*\d+\.|\n\n|\Z)', re.DOTALL | re.MULTILINE)
    # Check if list pattern is present before calling extract_list_items
    if list(list_questions_pattern.finditer(text_block + "\n\n")): 
        list_questions = extract_list_items(text_block) 
        return [q for q in list_questions if q]
    
    return []

def extract_table_data(table: Dict[str, Any]) -> List[List[str]]: 
    """
    Extracts data from a Document Intelligence table dictionary into a list of lists 
    (representing rows and columns).
    """
    table_data = []
    cells = table.get("cells")
    if not cells: 
        return table_data

    # Determine maximum row and column indices to create a grid
    max_row = max(c.get("row_index", -1) for c in cells) if cells else -1
    max_col = max(c.get("column_index", -1) for c in cells) if cells else -1

    if max_row < 0 or max_col < 0: 
        logger.warning(f"Invalid table structure: max_row={max_row}, max_col={max_col}. Skipping table data extraction.")
        return table_data

    # Initialize grid with empty strings
    grid = [['' for _ in range(max_col + 1)] for _ in range(max_row + 1)]
    for cell in cells:
        row_idx = cell.get("row_index")
        col_idx = cell.get("column_index")
        content = cell.get("content", "")
        # Place cell content into the grid based on its row and column index
        if row_idx is not None and col_idx is not None and 0 <= row_idx <= max_row and 0 <= col_idx <= max_col:
            grid[row_idx][col_idx] = clean_text(content)
        else:
            logger.warning(f"Cell skipped due to invalid indices: row={row_idx}, col={col_idx}, content='{content[:50]}'")

    # Convert the grid into the final list of lists format
    for row in grid:
        table_data.append(row)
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
    # Initialize the top-level restructured document structure
    restructured_doc = {
        "document_id": os.path.splitext(file_name)[0], # Base ID derived from file name
        "file_name": file_name, 
        "sp_id": sp_id, # Include SharePoint ID at the document level
        "content_sections": []
    }

    slides_data = [] # List to hold individual section (slide) documents

    # Basic check for presence of paragraphs, as they form the core of text content
    if not analyze_result.get("paragraphs"):
        logger.warning(f"No paragraphs found in document analysis result for '{file_name}'. Skipping restructuring.")
        return restructured_doc

    try:
        # Step 1: Aggregate paragraph and table content per page
        page_content_map: Dict[int, Dict[str, Any]] = {}
        
        for paragraph in analyze_result.get("paragraphs", []):
            # Ensure boundingRegions and pageNumber exist to associate content with a page
            if paragraph.get("boundingRegions") and len(paragraph["boundingRegions"]) > 0:
                page_number = paragraph["boundingRegions"][0].get("pageNumber")
                if page_number is not None:
                    # Initialize page entry if not already present
                    if page_number not in page_content_map:
                        page_content_map[page_number] = {
                            "text_content": "",
                            "tables": [],
                            "title": None,
                        }
                    
                    # Distinguish titles/headers from main text content
                    content = paragraph.get("content", "")
                    if paragraph.get("role") in ["title", "pageHeader", "sectionHeading"]:
                        if page_content_map[page_number]["title"] is None:
                            page_content_map[page_number]["title"] = clean_text(content)
                        else: 
                            # If multiple titles/headings on a page, append to text_content
                            page_content_map[page_number]["text_content"] += " " + clean_text(content)
                    else:
                        page_content_map[page_number]["text_content"] += " " + clean_text(content)
                else:
                    logger.debug(f"Paragraph skipped due to missing pageNumber in boundingRegions: {paragraph.get('content', 'No content')[:50]}...")
            else:
                logger.debug(f"Paragraph skipped due to missing boundingRegions: {paragraph.get('content', 'No content')[:50]}...")
                
        for table in analyze_result.get("tables", []):
            if table.get("boundingRegions") and len(table["boundingRegions"]) > 0:
                page_number = table["boundingRegions"][0].get("pageNumber")
                if page_number is not None and page_number in page_content_map:
                    page_content_map[page_number]["tables"].append(table) 
                else:
                    logger.debug(f"Table skipped due to missing boundingRegions/pageNumber or page not in map.")
            else:
                logger.debug(f"Table skipped due to missing boundingRegions.")


        # Step 2: Process each page as a distinct content section
        # Iterate through sorted page numbers to maintain document order
        for page_num in sorted(page_content_map.keys()):
            page_data = page_content_map.get(page_num, {
                "text_content": "",
                "tables": [],
                "title": None,
            })
            
            # Determine the section title, preferring identified titles, else a generic 'Page X'
            section_title = page_data["title"] if page_data["title"] else f"Page {page_num}"
            raw_page_text = page_data["text_content"].strip()
            
            temp_full_text = raw_page_text # A mutable copy for content removal during extraction

            # Create a unique ID for each section incorporating file name, SharePoint ID, and page number
            sanitized_file_name_base = os.path.splitext(file_name)[0].lower().replace(' ', '_').replace('-', '_')
            sanitized_sp_id = sp_id.replace('-', '').lower() 
            section_id = f"{sanitized_file_name_base}_{sanitized_sp_id}_slide-{page_num}"
            
            # Initialize the section document structure
            section_doc: Dict[str, Any] = {
                "id": section_id,
                "document_id": restructured_doc["document_id"], # Link section back to its parent document
                "sp_id": sp_id, # Also include SP ID at the section level for convenience
                "slide_number": page_num,
                "section_title": section_title,
                "last_modified": time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
            }

            # Extract and process tables present on the current page
            current_page_tables = page_data.get("tables", [])
            extracted_structured_tables = []
            for table_obj in current_page_tables:
                table_data = extract_table_data(table_obj) 
                if table_data:
                    extracted_structured_tables.append(table_data)
                    # Attempt to remove table content from the raw page text to avoid duplication
                    # Flatten the table data to search for its content
                    table_content_flat = " ".join([" ".join(str(cell) for cell in row) for row in table_data if row]) # Ensure row is not empty
                    # Use re.escape for the table content to handle special regex characters
                    temp_full_text = re.sub(re.escape(table_content_flat), '', temp_full_text, 1) if table_content_flat else temp_full_text
            if extracted_structured_tables:
                section_doc["tables"] = extracted_structured_tables
            
            # Apply specific parsing logic based on section title keywords
            # This large if/elif block processes structured content within each section
            if "HPL ACPS & VAAS" in section_title.upper():
                skills_section_match = re.search(r"(?i)(Meta-thinking:.+?)(?=Which HPL skills have you used this lesson and how\?|Cultural Identity Link:|Meaningful connections:|\Z)", temp_full_text, re.DOTALL)
                if skills_section_match:
                    skills_text = skills_section_match.group(1)
                    skills_list = [clean_text(s.strip()) for s in re.split(r'\n(?=[A-Za-z]+\-thinking:|[A-Za-z]+: as students)', skills_text) if s.strip()]
                    final_skills = []
                    for skill_phrase in skills_list:
                        sentences = re.split(r'(?<=[.!?])\s+', skill_phrase) # Split into sentences to refine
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
            
            elif "LEARNING OBJECTIVES" in section_title.upper():
                date_match = re.search(r"(?i)Date:\s*(.+?)(?=\n|Learning Objective:|\Z)", temp_full_text, re.DOTALL)
                if date_match:
                    section_doc["date"] = clean_text(date_match.group(1))
                    temp_full_text = temp_full_text.replace(date_match.group(0), '', 1).strip()

                learning_objective_match = re.search(r"(?i)Learning Objective:\s*(.+?)(?=Lesson Outcomes:|\Z)", temp_full_text, re.DOTALL)
                if learning_objective_match:
                    section_doc["learning_objective"] = clean_text(learning_objective_match.group(1))
                    temp_full_text = temp_full_text.replace(learning_objective_match.group(0), '', 1).strip()

                outcomes_match = re.search(r"(?i)Lesson Outcomes:\s*Discover:\s*(.+?)Develop:\s*(.+?)Master:\s*(.+)", temp_full_text, re.DOTALL)
                if outcomes_match:
                    section_doc["outcomes"] = {
                        "discover": clean_text(outcomes_match.group(1)),
                        "develop": clean_text(outcomes_match.group(2)),
                        "master": clean_text(outcomes_match.group(3))
                    }
                    temp_full_text = temp_full_text.replace(outcomes_match.group(0), '', 1).strip()

            elif "SUCCESS CRITERIA" in section_title.upper():
                found_criteria = []
                # First, try to extract from tables (if present and structured)
                if "tables" in section_doc: 
                    for table_data_list in section_doc["tables"]: 
                        for row in table_data_list: 
                            if len(row) > 1 and row[0].isdigit(): # Simple check for numerical ID
                                try:
                                    found_criteria.append({"id": int(row[0]), "description": clean_text(row[1])})
                                except ValueError:
                                    pass # Skip if conversion to int fails
                # If no criteria found in tables, try extracting from text as list items
                if not found_criteria: 
                    criteria_list = extract_list_items(temp_full_text)
                    found_criteria = [{"id": i + 1, "description": item} for i, item in enumerate(criteria_list)]
                
                if found_criteria:
                    section_doc["criteria"] = found_criteria
                    # Remove extracted criteria from the main text
                    for item_dict in found_criteria:
                        pattern_to_remove = r'(?m)^\s*(?:\d+\.|\-|\*)\s*' + re.escape(item_dict['description'])
                        try:
                            temp_full_text = re.sub(pattern_to_remove, '', temp_full_text, 1)
                        except re.error as e:
                            logger.error(f"Regex error removing criteria: {e} for pattern: {pattern_to_remove}, item: '{item_dict['description']}'")
                            pass
                temp_full_text = clean_text(temp_full_text)

            elif "KEY VOCABULARY" in section_title.upper():
                found_vocab = []
                # First, try to extract from tables
                if "tables" in section_doc: 
                    for table_data_list in section_doc["tables"]: 
                        for row in table_data_list: 
                            # Check if the first cell contains a colon or hyphen, or if both cells have content
                            if len(row) >= 2 and (':' in row[0] or '-' in row[0]): 
                                term_val = clean_text(row[0].split(':', 1)[0].split('-', 1)[0])
                                def_val = clean_text(row[1])
                                if term_val and def_val:
                                    found_vocab.append({"term": term_val, "definition": def_val})
                            elif len(row) >= 2 and row[0] and row[1]: 
                                found_vocab.append({"term": clean_text(row[0]), "definition": clean_text(row[1])})
                # If no vocabulary found in tables, try extracting from text as key-value pairs
                if not found_vocab: 
                    found_vocab = extract_key_value_pairs_from_text(temp_full_text)

                if found_vocab:
                    section_doc["vocabulary"] = found_vocab
                    # Remove extracted vocabulary from the main text
                    for item_dict in found_vocab:
                        try:
                            combined_text = f"{item_dict['term']}:{item_dict['definition']}"
                            if combined_text in temp_full_text:
                                temp_full_text = temp_full_text.replace(combined_text, '', 1)
                            else: # Fallback to removing parts if exact match fails
                                temp_full_text = temp_full_text.replace(item_dict['term'], '', 1).replace(item_dict['definition'], '', 1).strip()
                        except Exception as e:
                            logger.error(f"Error replacing vocabulary term/def: {e} for term: '{item_dict['term']}', def: '{item_dict['definition']}'")
                            pass
                temp_full_text = clean_text(temp_full_text)
                # Remove common numerical patterns that might be mistaken for vocabulary in the remaining text
                temp_full_text = re.sub(r'\b\d+\s*\n\s*\d+\b|\b[A-Za-z]{1}\s*\d+\b', '', temp_full_text).strip()

            elif "GL PRACTICE" in section_title.upper() or "AFL.1" in section_title.upper() or "AFL.2" in section_title.upper() or "CHALLENGE" in section_title.upper():
                questions = extract_questions_from_text(temp_full_text)
                if questions:
                    section_doc["questions"] = questions
                    # Remove extracted questions from the main text
                    for q_text in questions:
                        pattern_to_remove = r'(?m)^\s*(?:Q?\d+\.\s*)?' + re.escape(q_text)
                        try:
                            temp_full_text = re.sub(pattern_to_remove, '', temp_full_text, 1)
                        except re.error as e:
                            logger.error(f"Regex error removing question: {e} for pattern: {pattern_to_remove}, question: '{q_text}'")
                            pass
                temp_full_text = clean_text(temp_full_text)

                # Special handling for Challenge section with prompt and answer
                challenge_match = re.search(r"(?i)Challenge:\s*(.+?)(?:\nAnswer:|\Z)", temp_full_text, re.DOTALL)
                challenge_answer_match = re.search(r"(?i)Answer:\s*(.+)", temp_full_text, re.DOTALL)
                
                if challenge_match:
                    challenge_prompt = clean_text(challenge_match.group(1))
                    # Remove common classification boilerplate
                    if "Classification: General Internal Purpose" in challenge_prompt:
                        challenge_prompt = challenge_prompt.replace("Classification: General Internal Purpose", "").strip()
                    
                    section_doc["challenge"] = {"prompt": challenge_prompt}
                    temp_full_text = temp_full_text.replace(challenge_match.group(0), '', 1).strip()

                    # Only link answer if it appears after the challenge prompt
                    if challenge_answer_match and challenge_answer_match.start() > challenge_match.end(): 
                        section_doc["challenge"]["answer"] = clean_text(challenge_answer_match.group(1))
                        if "Classification: General Internal Purpose" in section_doc["challenge"]["answer"]:
                            section_doc["challenge"]["answer"] = section_doc["challenge"]["answer"].replace("Classification: General Internal Purpose", "").strip()
                        temp_full_text = temp_full_text.replace(challenge_answer_match.group(0), '', 1).strip()
                
                if "ANSWERS" in section_title.upper():
                    answers = extract_list_items(temp_full_text)
                    if answers:
                        section_doc["answers"] = answers
                        # Remove extracted answers from the main text
                        for ans_text in answers:
                            pattern_to_remove = r'(?m)^\s*(?:\d+\.\s*)?' + re.escape(ans_text)
                            try:
                                temp_full_text = re.sub(pattern_to_remove, '', temp_full_text, 1)
                            except re.error as e:
                                logger.error(f"Regex error removing answer: {e} for pattern: {pattern_to_remove}, answer: '{ans_text}'")
                                pass
                        temp_full_text = clean_text(temp_full_text)

            elif any(keyword in section_title.upper() for keyword in ["TEACHER INPUT", "MAIN ACTIVITY", "STRETCH/", "CHALLENGE /MASTER", "INDEPENDENT PRACTICE / MASTER"]):
                summary_match = re.search(r"(?i)Summary:\s*(.+)", temp_full_text, re.DOTALL)
                if summary_match:
                    section_doc["summary"] = clean_text(summary_match.group(1))
                    temp_full_text = temp_full_text.replace(summary_match.group(0), '', 1).strip()

            elif "REFLECTION" in section_title.upper():
                outcomes_match = re.search(r"(?i)Outcomes:\s*Discover:\s*(.+?)Develop:\s*(.+?)Master:\s*(.+)", temp_full_text, re.DOTALL)
                if outcomes_match:
                    section_doc["outcomes"] = {
                        "discover": clean_text(outcomes_match.group(1)),
                        "develop": clean_text(outcomes_match.group(2)),
                        "master": clean_text(outcomes_match.group(3))
                    }
                    temp_full_text = temp_full_text.replace(outcomes_match.group(0), '', 1).strip()
                
                # Any remaining text in reflection section is treated as notes
                if temp_full_text.strip():
                    section_doc["reflection_notes"] = temp_full_text.strip()
                    temp_full_text = "" # Mark as consumed


            # Final cleaning of common boilerplate text from the remaining content
            temp_full_text = re.sub(r"Classification: General Internal Purpose", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = re.sub(r"White Rose MATHS|White Rose Education \d{4}", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = re.sub(r"Metathinking Falcon|Analysing Owl|Realising Ant|Linking Spider|Creating Camel|Empathetic Dolphin|Hard-working Beaver", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = re.sub(r"Which HPL character have you used in this lesson\?\nWhich HPL skills have you used this lesson and how\?", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = re.sub(r"Remember to self-assess your learning against the success criteria\.", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = re.sub(r"Visual Keys\s*Higher order thinking question\s*timer/fluency\s*Collaboration\s*Creativity\s*Communication\s*Courage\s*Critical thinking\s*Talk to your partner\s*Assessment for learning", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = clean_text(temp_full_text) # One final clean

            section_doc["content"] = temp_full_text.strip() # The remaining text is the general content of the section

            slides_data.append(section_doc)

    except (KeyError, IndexError, TypeError) as e:
        logger.error(f"Error during restructuring for file '{file_name}': {e}. Analyze result might be in an unexpected format or parsing logic failed.", exc_info=True)
        # In case of an error, still return what was processed so far
        restructured_doc["content_sections"] = slides_data
        return restructured_doc 

    restructured_doc["content_sections"] = slides_data 
    return restructured_doc
