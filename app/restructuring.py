import os
import re
import json
import logging
from typing import List, Dict, Any, Optional
import time # Import the time module
# Import Azure AI Document Intelligence models if not already done in the environment
# from azure.ai.documentintelligence.models import AnalyzeResult, DocumentParagraph, DocumentTable

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# --- Helper Functions for Content Extraction ---

def clean_text(text: str) -> str:
    """Cleans text by handling hyphenated words, extra spaces, etc."""
    if text is None:
        return ""
    text = re.sub(r'(\w+)-\n(\w+)', r'\1\2', text) # Handle hyphenated words across lines
    text = re.sub(r'\s{2,}', ' ', text) # Replace multiple spaces with single space
    text = text.replace('  ', ' ') # Catch any remaining double spaces
    return text.strip()

def extract_list_items(text_block: str) -> List[str]:
    """
    Extracts bulleted/numbered list items from a text block.
    Improved to handle various list formats more robustly and multi-line items.
    """
    if not text_block:
        return []
    items = []
    # Pattern to match numbered lists (1., 2.), bullet points (-, *), allowing for multi-line content
    list_item_pattern = re.compile(
        r'^\s*(?P<marker>(?:\d+\.|\-|\*))\s*(?P<content>.*?)(?=\n\s*(?:\d+\.|\-|\*)|(?:\n{2,})|\Z)',
        re.DOTALL | re.MULTILINE
    )
    # Add a sentinel to ensure the last item is matched
    matches = list_item_pattern.finditer(text_block + "\n\n\n") 
    
    for match in matches:
        item_content = match.group('content')
        items.append(clean_text(item_content))
    return [item for item in items if item] # Filter out empty items

def extract_key_value_pairs_from_text(text_block: str) -> List[Dict[str, str]]:
    """Extracts key-value pairs (e.g., for vocabulary) from a text block."""
    if not text_block:
        return []
    pairs = []
    # Pattern to find "Key: Value" or "Key - Value", allowing for multiline values.
    # It now looks for a key followed by : or -, then the value,
    # and ends when another similar key-value pattern starts or a double newline.
    key_value_pattern = re.compile(
        r'^\s*(?P<key>[A-Za-z\s\-\.\']{2,}?)\s*[:\-]\s*(?P<value>.*?)(?=\n\s*[A-Za-z\s\-\.\']{2,}?\s*[:\-]|(?:\n{2,})|\Z)',
        re.DOTALL | re.MULTILINE
    )
    matches = key_value_pattern.finditer(text_block + "\n\n") # Add sentinel for last match
    for match in matches:
        pairs.append({"term": clean_text(match.group('key')), "definition": clean_text(match.group('value'))})
    return pairs

def extract_questions_from_text(text_block: str) -> List[str]:
    """Extracts questions from a text block, supporting Qx. format or general lists."""
    if not text_block:
        return []
    questions = []
    # Updated pattern to be more flexible, capturing Q followed by number and content
    # or just numbered lists that look like questions.
    q_pattern = re.compile(r'^(Q\d+\.\s*.+?)(?=\nQ\d+\.|\n\d+\.|\Z)', re.DOTALL | re.MULTILINE)
    q_matches = q_pattern.findall(text_block + "\nQ") # Add sentinel for last Q
    
    if q_matches:
        for match in q_matches:
            questions.append(clean_text(match))
        return [q for q in questions if q]

    # Fallback to general list item extraction if Q#. pattern not found or for numbered questions without 'Q'
    list_questions_pattern = re.compile(r'^\s*(\d+\.\s*.+?)(?=\n\s*\d+\.|\n\n|\Z)', re.DOTALL | re.MULTILINE)
    list_q_matches = list_questions_pattern.finditer(text_block + "\n\n")
    if list(list_q_matches): # Check if any matches are found for numbered lists
        list_questions = extract_list_items(text_block) # Re-use robust list item extraction
        return [q for q in list_questions if q]
    
    return []

def extract_table_data(table: Any) -> List[List[str]]: # Use Any for DocumentTable as it's not directly imported here
    """Extracts data from a DocumentTable object into a list of lists (rows and columns)."""
    table_data = []
    if not hasattr(table, 'cells') or not table.cells: # Check for cells attribute
        return table_data

    max_row = max(c.row_index for c in table.cells)
    max_col = max(c.column_index for c in table.cells)

    grid = [['' for _ in range(max_col + 1)] for _ in range(max_row + 1)]
    for cell in table.cells:
        grid[cell.row_index][cell.column_index] = clean_text(cell.content)

    for row in grid:
        table_data.append(row)
    return table_data

# --- Main Restructuring Function ---

def restructure_document_to_desired_format(
    analyze_result: Dict[str, Any], # Changed from AnalyzeResult for broader compatibility
    file_name: str
) -> Dict[str, Any]: # Changed return type to Dict as it returns one document with sections
    """
    Restructures the output from Azure AI Document Intelligence into a desired format for indexing.
    This version uses the structural roles and kinds from the DI output for more reliable extraction
    and extracts specific content into dedicated fields.
    """
    restructured_doc = {
        "document_id": os.path.splitext(file_name)[0],
        "file_name": file_name, # Kept for internal tracking in this output, though not indexed
        "content_sections": []
    }

    # Initialize slides_data here to ensure it's always defined
    slides_data = []

    if not analyze_result.get("paragraphs"):
        logger.warning("No paragraphs found in document analysis result.")
        return restructured_doc

    try:
        page_content_map = {}
        
        # Aggregate content by page number
        for paragraph in analyze_result.get("paragraphs", []):
            # Ensure boundingRegions and pageNumber exist
            if paragraph.get("boundingRegions") and len(paragraph["boundingRegions"]) > 0:
                page_number = paragraph["boundingRegions"][0].get("pageNumber")
                if page_number not in page_content_map:
                    page_content_map[page_number] = {
                        "text_content": "",
                        "tables": [],
                        "title": None,
                    }
                
                # Use 'role' to identify titles and other key sections
                if paragraph.get("role") in ["title", "pageHeader", "sectionHeading"]:
                    # Prioritize the first encountered title-like role on a page
                    if page_content_map[page_number]["title"] is None:
                        page_content_map[page_number]["title"] = clean_text(paragraph.get("content"))
                    else: # Append other content from title-like roles to main text
                        page_content_map[page_number]["text_content"] += " " + clean_text(paragraph.get("content"))
                else:
                    page_content_map[page_number]["text_content"] += " " + clean_text(paragraph.get("content"))
            else:
                logger.debug(f"Paragraph skipped due to missing boundingRegions/pageNumber: {paragraph.get('content', 'No content')[:50]}...")
                
        for table in analyze_result.get("tables", []):
            if table.get("boundingRegions") and len(table["boundingRegions"]) > 0:
                page_number = table["boundingRegions"][0].get("pageNumber")
                if page_number in page_content_map:
                    page_content_map[page_number]["tables"].append(table) # Append full table object
            else:
                logger.debug(f"Table skipped due to missing boundingRegions/pageNumber.")


        # Process aggregated content to create sections
        # Iterate based on page numbers from analyze_result.pages to ensure all pages are covered
        for page_info in analyze_result.get("pages", []):
            page_num = page_info.page_number
            page_data = page_content_map.get(page_num, {
                "text_content": "",
                "tables": [],
                "title": None,
            })
            
            section_title = page_data["title"] if page_data["title"] else f"Page {page_num}"
            raw_page_text = page_data["text_content"].strip()
            
            # Use a mutable copy for modifications during specific extraction
            temp_full_text = raw_page_text 

            # Sanitize the file name for ID creation
            sanitized_file_name = os.path.splitext(file_name)[0].replace(' ', '_').replace('-', '_')
            section_id = f"{sanitized_file_name}_slide-{page_num}"
            
            # Initialize the section document with base fields
            section_doc: Dict[str, Any] = {
                "id": section_id,
                "slide_number": page_num,
                "section_title": section_title,
                "last_modified": time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                # "source_pdf_filename": file_name, # Removed as per user request to remove from index
            }

            # --- Table Data Extraction ---
            current_page_tables = page_data.get("tables", [])
            extracted_structured_tables = []
            for table_obj in current_page_tables:
                table_data = extract_table_data(table_obj)
                if table_data:
                    extracted_structured_tables.append(table_data)
                    # Attempt to remove the table's content from the full_text to avoid duplication.
                    # This is heuristic and might not be perfect for all table layouts.
                    table_content_flat = " ".join([" ".join(row) for row in table_data])
                    temp_full_text = temp_full_text.replace(table_content_flat, '', 1) # Replace once
            if extracted_structured_tables:
                section_doc["tables"] = extracted_structured_tables

            # --- Specific Field Extraction based on Title/Content Patterns ---
            
            # HPL ACPS & VAAS related extraction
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
            
            # LEARNING OBJECTIVES related extraction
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

            # SUCCESS CRITERIA related extraction
            elif "SUCCESS CRITERIA" in section_title.upper():
                found_criteria = []
                # Prioritize extraction from 'tables' if available and structured
                if "tables" in section_doc: # Check section_doc for tables
                    for table_data_list in section_doc["tables"]: # Iterate through list of tables
                        for row in table_data_list: # Iterate through rows in a table
                            if len(row) > 1 and row[0].isdigit(): # Simple heuristic for numbered criteria
                                try:
                                    found_criteria.append({"id": int(row[0]), "description": clean_text(row[1])})
                                except ValueError:
                                    pass # Not a valid number
                if not found_criteria: # Fallback to text extraction if not found in tables
                    criteria_list = extract_list_items(temp_full_text)
                    found_criteria = [{"id": i + 1, "description": item} for i, item in enumerate(criteria_list)]
                
                if found_criteria:
                    section_doc["criteria"] = found_criteria
                    # Remove extracted content from temp_full_text
                    for item_dict in found_criteria:
                        pattern_to_remove = r'(?m)^\s*(?:\d+\.|\-|\*)\s*' + re.escape(item_dict['description'])
                        try:
                            temp_full_text = re.sub(pattern_to_remove, '', temp_full_text, 1)
                        except re.error as e:
                            logger.error(f"Regex error removing criteria: {e} for pattern: {pattern_to_remove}, item: '{item_dict['description']}'")
                            pass
                temp_full_text = clean_text(temp_full_text)

            # KEY VOCABULARY related extraction
            elif "KEY VOCABULARY" in section_title.upper():
                found_vocab = []
                # Prioritize extraction from 'tables' if available and structured
                if "tables" in section_doc: # Check section_doc for tables
                    for table_data_list in section_doc["tables"]: # Iterate through list of tables
                        for row in table_data_list: # Iterate through rows in a table
                            if len(row) >= 2 and (':' in row[0] or '-' in row[0]): # Basic check for key-value in first cell
                                term_val = clean_text(row[0].split(':', 1)[0].split('-', 1)[0])
                                def_val = clean_text(row[1])
                                if term_val and def_val:
                                    found_vocab.append({"term": term_val, "definition": def_val})
                            elif len(row) >= 2 and row[0] and row[1]: # Treat as two columns
                                found_vocab.append({"term": clean_text(row[0]), "definition": clean_text(row[1])})
                if not found_vocab: # Fallback to text extraction
                    found_vocab = extract_key_value_pairs_from_text(temp_full_text)

                if found_vocab:
                    section_doc["vocabulary"] = found_vocab
                    # Remove extracted content from temp_full_text
                    for item_dict in found_vocab:
                        try:
                            # Try to remove the full matched string from the original text if available
                            # This is a heuristic and might need refinement for complex cases
                            combined_text = f"{item_dict['term']}:{item_dict['definition']}"
                            if combined_text in temp_full_text:
                                temp_full_text = temp_full_text.replace(combined_text, '', 1)
                            else:
                                temp_full_text = temp_full_text.replace(item_dict['term'], '', 1).replace(item_dict['definition'], '', 1).strip()
                        except Exception as e:
                            logger.error(f"Error replacing vocabulary term/def: {e} for term: '{item_dict['term']}', def: '{item_dict['definition']}'")
                            pass
                temp_full_text = clean_text(temp_full_text)
                # Remove diagram labels/numbers that might be in full_text
                temp_full_text = re.sub(r'\b\d+\s*\n\s*\d+\b|\b[A-Za-z]{1}\s*\d+\b', '', temp_full_text).strip()

            # GL PRACTICE, AFL.1, AFL.2 related extraction (Questions and Challenges)
            elif "GL PRACTICE" in section_title.upper() or "AFL.1" in section_title.upper() or "AFL.2" in section_title.upper() or "CHALLENGE" in section_title.upper():
                questions = extract_questions_from_text(temp_full_text)
                if questions:
                    section_doc["questions"] = questions
                    for q_text in questions:
                        pattern_to_remove = r'(?m)^\s*(?:Q?\d+\.\s*)?' + re.escape(q_text)
                        try:
                            temp_full_text = re.sub(pattern_to_remove, '', temp_full_text, 1)
                        except re.error as e:
                            logger.error(f"Regex error removing question: {e} for pattern: {pattern_to_remove}, question: '{q_text}'")
                            pass
                temp_full_text = clean_text(temp_full_text)

                challenge_match = re.search(r"(?i)Challenge:\s*(.+?)(?:\nAnswer:|\Z)", temp_full_text, re.DOTALL)
                challenge_answer_match = re.search(r"(?i)Answer:\s*(.+)", temp_full_text, re.DOTALL)
                
                if challenge_match:
                    challenge_prompt = clean_text(challenge_match.group(1))
                    if "Classification: General Internal Purpose" in challenge_prompt:
                        challenge_prompt = challenge_prompt.replace("Classification: General Internal Purpose", "").strip()
                    
                    section_doc["challenge"] = {"prompt": challenge_prompt}
                    temp_full_text = temp_full_text.replace(challenge_match.group(0), '', 1).strip()

                    if challenge_answer_match and challenge_answer_match.start() > challenge_match.end(): # Ensure answer is after challenge
                        section_doc["challenge"]["answer"] = clean_text(challenge_answer_match.group(1))
                        if "Classification: General Internal Purpose" in section_doc["challenge"]["answer"]:
                            section_doc["challenge"]["answer"] = section_doc["challenge"]["answer"].replace("Classification: General Internal Purpose", "").strip()
                        temp_full_text = temp_full_text.replace(challenge_answer_match.group(0), '', 1).strip()
                
                # If the slide title is specifically an "Answers" slide (e.g., AFL.1 Answers)
                if "ANSWERS" in section_title.upper():
                    answers = extract_list_items(temp_full_text)
                    if answers:
                        section_doc["answers"] = answers
                        for ans_text in answers:
                            pattern_to_remove = r'(?m)^\s*(?:\d+\.\s*)?' + re.escape(ans_text)
                            try:
                                temp_full_text = re.sub(pattern_to_remove, '', temp_full_text, 1)
                            except re.error as e:
                                logger.error(f"Regex error removing answer: {e} for pattern: {pattern_to_remove}, answer: '{ans_text}'")
                                pass
                        temp_full_text = clean_text(temp_full_text)

            # TEACHER INPUT / MAIN ACTIVITY / STRETCH/ CHALLENGE related extraction
            elif any(keyword in section_title.upper() for keyword in ["TEACHER INPUT", "MAIN ACTIVITY", "STRETCH/", "CHALLENGE /MASTER", "INDEPENDENT PRACTICE / MASTER"]):
                summary_match = re.search(r"(?i)Summary:\s*(.+)", temp_full_text, re.DOTALL)
                if summary_match:
                    section_doc["summary"] = clean_text(summary_match.group(1))
                    temp_full_text = temp_full_text.replace(summary_match.group(0), '', 1).strip()

            # REFLECTION related extraction
            elif "REFLECTION" in section_title.upper():
                outcomes_match = re.search(r"(?i)Outcomes:\s*Discover:\s*(.+?)Develop:\s*(.+?)Master:\s*(.+)", temp_full_text, re.DOTALL)
                if outcomes_match:
                    section_doc["outcomes"] = {
                        "discover": clean_text(outcomes_match.group(1)),
                        "develop": clean_text(outcomes_match.group(2)),
                        "master": clean_text(outcomes_match.group(3))
                    }
                    temp_full_text = temp_full_text.replace(outcomes_match.group(0), '', 1).strip()
                
                # The remaining content in temp_full_text can be general reflection notes
                if temp_full_text.strip():
                    section_doc["reflection_notes"] = temp_full_text.strip()
                    temp_full_text = "" # Clear after moving to specific field


            # Final clean-up of remaining text: remove common footers/headers and other noise
            temp_full_text = re.sub(r"Classification: General Internal Purpose", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = re.sub(r"White Rose MATHS|White Rose Education \d{4}", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = re.sub(r"Metathinking Falcon|Analysing Owl|Realising Ant|Linking Spider|Creating Camel|Empathetic Dolphin|Hard-working Beaver", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = re.sub(r"Which HPL character have you used in this lesson\?\nWhich HPL skills have you used this lesson and how\?", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = re.sub(r"Remember to self-assess your learning against the success criteria\.", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = re.sub(r"Visual Keys\s*Higher order thinking question\s*timer/fluency\s*Collaboration\s*Creativity\s*Communication\s*Courage\s*Critical thinking\s*Talk to your partner\s*Assessment for learning", "", temp_full_text, flags=re.IGNORECASE)
            temp_full_text = clean_text(temp_full_text)

            section_doc["content"] = temp_full_text.strip() # The remaining text after specific extractions

            slides_data.append(section_doc)

        # Removed the unused process_pdf_with_document_intelligence and __main__ block
        # as this file is intended to be imported as a module for restructuring.

    except (KeyError, IndexError, TypeError) as e:
        logger.error(f"Error during restructuring: {e}. Analyze result might be in an unexpected format.", exc_info=True)
        # Ensure slides_data is returned even on error if it was partially populated
        restructured_doc["content_sections"] = slides_data
        return restructured_doc # Return what's been built so far or an empty doc on error

    restructured_doc["content_sections"] = slides_data # Assign the collected slide docs
    return restructured_doc
