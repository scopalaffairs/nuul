#!/usr/bin/env python3
"""
Tag Cleanup Script - Fix 34k duplicate tags performance issue
Merges similar tags and removes duplicates
"""

import sys
from pathlib import Path
import re

# Add the parent directory to the path
sys.path.insert(0, str(Path(__file__).parent.parent))

from models import engine
from sqlalchemy import text
from collections import defaultdict

def normalize_tag(tag):
    """Normalize tags for similarity detection"""
    if not tag:
        return ""
    
    # Convert to lowercase
    tag = tag.lower().strip()
    
    # Remove common prefixes/suffixes
    tag = re.sub(r'^(tag|label|category)[:_-]', '', tag)
    tag = re.sub(r'[:_-](tag|label|category)$', '', tag)
    
    # Replace common separators with underscores
    tag = re.sub(r'[_\s-]+', '_', tag)
    
    # Remove special characters except underscores
    tag = re.sub(r'[^a-zA-Z0-9_äöüß]', '', tag)
    
    return tag

def find_similar_tags():
    """Find groups of similar tags"""
    print("🔍 Analyzing 34k tags for duplicates...")
    
    with engine.connect() as conn:
        # Get all unique tags with their frequencies
        result = conn.execute(text("""
            SELECT tag, COUNT(*) as frequency 
            FROM classification_tags 
            WHERE tag IS NOT NULL AND tag != 'error' AND tag != ''
            GROUP BY tag 
            ORDER BY frequency DESC
        """))
        
        tag_data = result.fetchall()
        print(f"📊 Found {len(tag_data)} unique tags")
        
        # Group similar tags
        tag_groups = defaultdict(list)
        
        for row in tag_data:
            original_tag = row.tag
            normalized = normalize_tag(original_tag)
            
            if normalized:  # Skip empty normalized tags
                tag_groups[normalized].append({
                    'original': original_tag,
                    'frequency': row.frequency
                })
        
        # Find groups with duplicates
        duplicate_groups = {
            norm: group for norm, group in tag_groups.items() 
            if len(group) > 1
        }
        
        print(f"🔄 Found {len(duplicate_groups)} groups with similar tags")
        
        return duplicate_groups, tag_groups

def cleanup_tag_duplicates(duplicate_groups, dry_run=True):
    """Merge duplicate tags - keep the most frequent one"""
    
    total_savings = 0
    merge_actions = []
    
    for normalized, duplicates in duplicate_groups.items():
        if len(duplicates) < 2:
            continue
            
        # Sort by frequency, keep the most frequent
        sorted_tags = sorted(duplicates, key=lambda x: x['frequency'], reverse=True)
        keeper = sorted_tags[0]
        to_merge = sorted_tags[1:]
        
        merge_count = sum(tag['frequency'] for tag in to_merge)
        total_savings += merge_count
        
        merge_actions.append({
            'keep': keeper['original'],
            'merge': [tag['original'] for tag in to_merge],
            'savings': merge_count
        })
        
        print(f"📝 {keeper['original']} <- {[t['original'] for t in to_merge]} (saves {merge_count} records)")
    
    print(f"\n💾 Total potential savings: {total_savings} tag records")
    print(f"📊 {len(merge_actions)} merge operations planned")
    
    if not dry_run and merge_actions:
        print("\n🔄 Executing merges...")
        
        with engine.connect() as conn:
            trans = conn.begin()
            try:
                for action in merge_actions:
                    keeper = action['keep']
                    for old_tag in action['merge']:
                        # Update all instances of old_tag to keeper
                        result = conn.execute(text("""
                            UPDATE classification_tags 
                            SET tag = :new_tag 
                            WHERE tag = :old_tag
                        """), {'new_tag': keeper, 'old_tag': old_tag})
                        
                        updated = result.rowcount
                        print(f"✅ Updated {updated} instances of '{old_tag}' to '{keeper}'")
                
                trans.commit()
                print("✅ All merges completed successfully!")
                
            except Exception as e:
                trans.rollback()
                print(f"❌ Merge failed: {e}")
                raise
    
    return merge_actions

def remove_junk_tags():
    """Remove obviously junk tags"""
    junk_patterns = [
        'error',
        'parsing_error',
        'classification_error',
        'null',
        'none',
        'undefined',
        '',
        ' ',
        '???',
        'unknown'
    ]
    
    print("\n🗑️ Removing junk tags...")
    
    with engine.connect() as conn:
        for pattern in junk_patterns:
            result = conn.execute(text("""
                DELETE FROM classification_tags 
                WHERE LOWER(tag) = LOWER(:pattern) OR tag = ''
            """), {'pattern': pattern})
            
            deleted = result.rowcount
            if deleted > 0:
                print(f"🗑️ Removed {deleted} instances of junk tag: '{pattern}'")

def analyze_tag_distribution():
    """Show tag distribution analysis"""
    print("\n📈 Tag Distribution Analysis")
    
    with engine.connect() as conn:
        # Most frequent tags
        result = conn.execute(text("""
            SELECT tag, COUNT(*) as count 
            FROM classification_tags 
            GROUP BY tag 
            ORDER BY count DESC 
            LIMIT 20
        """))
        
        print("\n🔝 Top 20 most frequent tags:")
        for row in result:
            print(f"   {row.tag}: {row.count}")
        
        # Statistics - show the REAL numbers
        stats = conn.execute(text("""
            SELECT 
                COUNT(*) as total_records,
                COUNT(DISTINCT tag) as unique_tags
            FROM classification_tags
        """)).fetchone()
        
        avg_freq = conn.execute(text("""
            SELECT AVG(tag_counts.count) as avg_frequency
            FROM (
                SELECT tag, COUNT(*) as count 
                FROM classification_tags 
                GROUP BY tag
            ) tag_counts
        """)).fetchone()
        
        print(f"\n📊 Overall Statistics:")
        print(f"   Total tag records: {stats.total_records}")
        print(f"   Unique tags: {stats.unique_tags}")
        print(f"   Average frequency: {avg_freq.avg_frequency:.2f}")
        print(f"   Duplication ratio: {stats.total_records / stats.unique_tags:.2f}x")

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Clean up duplicate tags")
    parser.add_argument("--dry-run", action="store_true", default=True, help="Show what would be done without executing")
    parser.add_argument("--execute", action="store_true", help="Actually perform the cleanup")
    parser.add_argument("--analysis-only", action="store_true", help="Only show analysis, no cleanup")
    
    args = parser.parse_args()
    
    print("🧹 Tag Cleanup Tool - Fixing 34k duplicate tags")
    print("=" * 60)
    
    # Always show analysis first
    analyze_tag_distribution()
    
    if not args.analysis_only:
        # Find similar tags
        duplicate_groups, all_groups = find_similar_tags()
        
        # Clean up junk
        if not args.dry_run and args.execute:
            remove_junk_tags()
        
        # Merge duplicates
        dry_run = not args.execute
        cleanup_tag_duplicates(duplicate_groups, dry_run=dry_run)
        
        if dry_run:
            print("\n⚠️ DRY RUN - No changes made. Use --execute to apply changes.")
            print("💡 Run with --analysis-only to see just the statistics")