/**
 * Constellation Navigator Frontend - Scopal Net Navigator UI
 * 
 * Interactive family/system constellation graph visualization with
 * natural language query interface and force-directed graph rendering.
 */

import * as d3 from 'd3';
import ForceGraph from 'force-graph';

class ConstellationNavigator {
    constructor() {
        this.apiBaseUrl = 'http://localhost:8000/api/constellation';
        this.graph = null;
        this.currentData = { people: [], events: [] };
        this.currentQuery = '';
        this.queryHistory = [];
        this.isLoading = false;
        
        this.init();
    }
    
    init() {
        this.createUI();
        this.initializeGraph();
        this.loadInitialData();
        this.setupEventHandlers();
    }
    
    createUI() {
        // Create main container
        const container = d3.select('#app')
            .append('div')
            .attr('class', 'constellation-navigator')
            .style('height', '100vh')
            .style('background', '#0a0a0a')
            .style('color', '#e0e0e0')
            .style('font-family', 'Inter, sans-serif');
        
        // Header section
        const header = container
            .append('div')
            .attr('class', 'nav-header')
            .style('padding', '20px')
            .style('background', 'linear-gradient(135deg, #1a1a2e, #16213e)')
            .style('border-bottom', '1px solid #2a2a3e');
        
        header.append('h1')
            .text('Scopal Net Navigator')
            .style('margin', '0')
            .style('font-size', '24px')
            .style('font-weight', '600')
            .style('color', '#00d4aa');
        
        header.append('p')
            .text('Analytic-Poetic Family Constellation Graph Navigator')
            .style('margin', '5px 0 0 0')
            .style('font-size', '14px')
            .style('color', '#a0a0b0')
            .style('opacity', '0.8');
        
        // Query interface section
        const querySection = container
            .append('div')
            .attr('class', 'query-section')
            .style('padding', '20px')
            .style('background', '#151515')
            .style('border-bottom', '1px solid #2a2a3e');
        
        // Query input container
        const queryContainer = querySection
            .append('div')
            .style('display', 'flex')
            .style('gap', '12px')
            .style('margin-bottom', '15px');
        
        // Query input field
        const queryInput = queryContainer
            .append('input')
            .attr('type', 'text')
            .attr('id', 'query-input')
            .attr('placeholder', 'Zeig mir alle Personen mit Archetype Bruchstelle und Feld Spiegelung...')
            .style('flex', '1')
            .style('padding', '12px 16px')
            .style('background', '#1f1f1f')
            .style('border', '1px solid #3a3a4e')
            .style('border-radius', '8px')
            .style('color', '#e0e0e0')
            .style('font-size', '14px')
            .style('outline', 'none')
            .style('transition', 'border-color 0.2s');
        
        // Query button
        const queryButton = queryContainer
            .append('button')
            .attr('id', 'query-button')
            .text('Query')
            .style('padding', '12px 24px')
            .style('background', 'linear-gradient(135deg, #00d4aa, #007a6b)')
            .style('border', 'none')
            .style('border-radius', '8px')
            .style('color', '#ffffff')
            .style('font-size', '14px')
            .style('font-weight', '500')
            .style('cursor', 'pointer')
            .style('transition', 'all 0.2s');
        
        // Example queries
        const examplesContainer = querySection
            .append('div')
            .style('display', 'flex')
            .style('gap', '8px')
            .style('flex-wrap', 'wrap');
        
        const examples = [
            'Bruchstellen mit Spiegelungsfeld',
            'Daniel: Beziehungen > 0.7',
            'Emotionale Initiation Events',
            'High Impact Events'
        ];
        
        examples.forEach(example => {
            examplesContainer
                .append('button')
                .attr('class', 'example-query')
                .text(example)
                .style('padding', '6px 12px')
                .style('background', '#2a2a3e')
                .style('border', '1px solid #3a3a4e')
                .style('border-radius', '16px')
                .style('color', '#c0c0d0')
                .style('font-size', '12px')
                .style('cursor', 'pointer')
                .style('transition', 'all 0.2s')
                .on('click', () => this.executeQuery(example));
        });
        
        // Main content area
        const mainContent = container
            .append('div')
            .attr('class', 'main-content')
            .style('display', 'flex')
            .style('height', 'calc(100vh - 200px)');
        
        // Graph visualization area
        const graphArea = mainContent
            .append('div')
            .attr('id', 'graph-container')
            .style('flex', '1')
            .style('position', 'relative')
            .style('background', '#0f0f0f');
        
        // Sidebar for results and details
        const sidebar = mainContent
            .append('div')
            .attr('class', 'sidebar')
            .style('width', '350px')
            .style('background', '#1a1a1a')
            .style('border-left', '1px solid #2a2a3e')
            .style('overflow-y', 'auto');
        
        // Status and results section
        this.createStatusSection(sidebar);
        this.createResultsSection(sidebar);
        
        // Loading overlay
        container
            .append('div')
            .attr('id', 'loading-overlay')
            .style('position', 'fixed')
            .style('top', '0')
            .style('left', '0')
            .style('width', '100vw')
            .style('height', '100vh')
            .style('background', 'rgba(0, 0, 0, 0.8)')
            .style('display', 'none')
            .style('align-items', 'center')
            .style('justify-content', 'center')
            .style('z-index', '1000')
            .append('div')
            .style('text-align', 'center')
            .style('color', '#00d4aa')
            .html('<div style="font-size: 18px; margin-bottom: 10px;">Processing Query...</div><div>🔄</div>');
    }
    
    createStatusSection(sidebar) {
        const statusSection = sidebar
            .append('div')
            .attr('class', 'status-section')
            .style('padding', '20px')
            .style('border-bottom', '1px solid #2a2a3e');
        
        statusSection.append('h3')
            .text('System Status')
            .style('margin', '0 0 15px 0')
            .style('color', '#00d4aa')
            .style('font-size', '16px');
        
        this.statusContent = statusSection
            .append('div')
            .attr('id', 'status-content')
            .style('font-size', '12px')
            .style('color', '#a0a0b0');
    }
    
    createResultsSection(sidebar) {
        const resultsSection = sidebar
            .append('div')
            .attr('class', 'results-section')
            .style('padding', '20px')
            .style('flex', '1')
            .style('overflow-y', 'auto');
        
        resultsSection.append('h3')
            .text('Query Results')
            .style('margin', '0 0 15px 0')
            .style('color', '#00d4aa')
            .style('font-size', '16px');
        
        // Query traces
        this.tracesContent = resultsSection
            .append('div')
            .attr('id', 'traces-content')
            .style('margin-bottom', '20px');
        
        // Notes
        this.notesContent = resultsSection
            .append('div')
            .attr('id', 'notes-content')
            .style('margin-bottom', '20px');
        
        // Results data
        this.resultsContent = resultsSection
            .append('div')
            .attr('id', 'results-content');
    }
    
    initializeGraph() {
        const container = document.getElementById('graph-container');
        
        this.graph = ForceGraph()(container)
            .graphData({ nodes: [], links: [] })
            .nodeAutoColorBy('group')
            .nodeCanvasObject((node, ctx, globalScale) => {
                this.drawNode(node, ctx, globalScale);
            })
            .nodePointerAreaPaint((node, color, ctx) => {
                ctx.fillStyle = color;
                const size = this.getNodeSize(node);
                ctx.beginPath();
                ctx.arc(node.x, node.y, size, 0, 2 * Math.PI, false);
                ctx.fill();
            })
            .linkColor(() => '#4a4a5e')
            .linkWidth(link => Math.sqrt(link.intensity * 5) + 1)
            .linkDirectionalArrowLength(6)
            .linkDirectionalArrowRelPos(1)
            .backgroundColor('#0f0f0f')
            .onNodeHover(this.handleNodeHover.bind(this))
            .onNodeClick(this.handleNodeClick.bind(this))
            .cooldownTime(3000)
            .d3Force('collision', d3.forceCollide(25));
    }
    
    drawNode(node, ctx, globalScale) {
        const size = this.getNodeSize(node);
        const fontSize = 10 / globalScale;
        
        // Node background
        ctx.fillStyle = this.getNodeColor(node);
        ctx.beginPath();
        ctx.arc(node.x, node.y, size, 0, 2 * Math.PI, false);
        ctx.fill();
        
        // Node border for archetypes
        if (node.archetypes && node.archetypes.length > 0) {
            ctx.strokeStyle = '#00d4aa';
            ctx.lineWidth = 2;
            ctx.stroke();
        }
        
        // Node label
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillStyle = '#ffffff';
        ctx.font = `${fontSize}px Inter, sans-serif`;
        ctx.fillText(node.name || node.id, node.x, node.y + size + 8);
        
        // Archetype indicators
        if (node.archetypes && node.archetypes.length > 0) {
            ctx.font = `${fontSize * 0.8}px Inter, sans-serif`;
            ctx.fillStyle = '#00d4aa';
            const archetypeText = node.archetypes.slice(0, 2).join(', ');
            ctx.fillText(archetypeText, node.x, node.y + size + 20);
        }
    }
    
    getNodeSize(node) {
        if (node.type === 'event') {
            return 8 + (node.impact * 15);
        } else {
            // Person node - size based on relation count
            const relationCount = node.relations ? node.relations.length : 0;
            return 12 + Math.sqrt(relationCount) * 3;
        }
    }
    
    getNodeColor(node) {
        if (node.type === 'event') {
            // Color events by impact
            const impact = node.impact || 0;
            if (impact > 0.8) return '#ff4757';
            if (impact > 0.6) return '#ffa726';
            if (impact > 0.4) return '#ffeb3b';
            return '#4fc3f7';
        } else {
            // Color people by archetype
            if (node.archetypes && node.archetypes.includes('Bruchstelle')) return '#e53e3e';
            if (node.archetypes && node.archetypes.includes('Katalysator')) return '#38b2ac';
            if (node.archetypes && node.archetypes.includes('Wächterin')) return '#805ad5';
            return '#4a5568';
        }
    }
    
    handleNodeHover(node, prevNode) {
        // Update cursor and node highlight
        document.querySelector('#graph-container canvas').style.cursor = node ? 'pointer' : 'default';
        
        if (node && node !== prevNode) {
            this.showNodeTooltip(node);
        } else if (!node) {
            this.hideNodeTooltip();
        }
    }
    
    handleNodeClick(node) {
        if (node) {
            this.showNodeDetails(node);
            
            // Center graph on clicked node
            this.graph.centerAt(node.x, node.y, 1000);
            this.graph.zoom(2, 1000);
        }
    }
    
    showNodeTooltip(node) {
        // Create or update tooltip
        let tooltip = d3.select('#node-tooltip');
        if (tooltip.empty()) {
            tooltip = d3.select('body')
                .append('div')
                .attr('id', 'node-tooltip')
                .style('position', 'absolute')
                .style('background', '#1f1f1f')
                .style('color', '#e0e0e0')
                .style('padding', '10px')
                .style('border-radius', '6px')
                .style('border', '1px solid #3a3a4e')
                .style('font-size', '12px')
                .style('max-width', '200px')
                .style('pointer-events', 'none')
                .style('z-index', '1000')
                .style('opacity', '0');
        }
        
        const content = this.formatNodeTooltip(node);
        tooltip.html(content)
            .style('opacity', '1')
            .style('left', (d3.event.pageX + 10) + 'px')
            .style('top', (d3.event.pageY + 10) + 'px');
    }
    
    hideNodeTooltip() {
        d3.select('#node-tooltip').style('opacity', '0');
    }
    
    formatNodeTooltip(node) {
        if (node.type === 'event') {
            return `
                <div><strong>${node.type}</strong></div>
                <div>Impact: ${(node.impact * 100).toFixed(0)}%</div>
                <div>Participants: ${node.participant_count || 0}</div>
                ${node.emotion ? `<div>Emotions: ${node.emotion.join(', ')}</div>` : ''}
                ${node.time ? `<div>Time: ${node.time}</div>` : ''}
            `;
        } else {
            return `
                <div><strong>${node.name}</strong></div>
                <div>Role: ${node.role}</div>
                ${node.archetypes ? `<div>Archetypes: ${node.archetypes.join(', ')}</div>` : ''}
                ${node.fields ? `<div>Fields: ${node.fields.join(', ')}</div>` : ''}
                <div>Relations: ${node.relations ? node.relations.length : 0}</div>
            `;
        }
    }
    
    showNodeDetails(node) {
        // Update sidebar with detailed node information
        const detailsHtml = this.formatNodeDetails(node);
        
        this.resultsContent.html('')
            .append('div')
            .style('background', '#2a2a3e')
            .style('padding', '15px')
            .style('border-radius', '8px')
            .style('margin-bottom', '15px')
            .html(detailsHtml);
    }
    
    formatNodeDetails(node) {
        if (node.type === 'event') {
            return `
                <h4 style="color: #00d4aa; margin: 0 0 10px 0;">Event: ${node.type}</h4>
                <div style="margin-bottom: 8px;"><strong>Impact:</strong> ${(node.impact * 100).toFixed(0)}%</div>
                <div style="margin-bottom: 8px;"><strong>Participants:</strong> ${node.participant_count || 0}</div>
                ${node.emotion ? `<div style="margin-bottom: 8px;"><strong>Emotions:</strong> ${node.emotion.join(', ')}</div>` : ''}
                ${node.fields ? `<div style="margin-bottom: 8px;"><strong>Fields:</strong> ${node.fields.join(', ')}</div>` : ''}
                ${node.tags ? `<div style="margin-bottom: 8px;"><strong>Tags:</strong> ${node.tags.join(', ')}</div>` : ''}
                ${node.time ? `<div style="margin-bottom: 8px;"><strong>Time:</strong> ${node.time}</div>` : ''}
            `;
        } else {
            return `
                <h4 style="color: #00d4aa; margin: 0 0 10px 0;">Person: ${node.name}</h4>
                <div style="margin-bottom: 8px;"><strong>Role:</strong> ${node.role}</div>
                ${node.archetypes ? `<div style="margin-bottom: 8px;"><strong>Archetypes:</strong> ${node.archetypes.join(', ')}</div>` : ''}
                ${node.fields ? `<div style="margin-bottom: 8px;"><strong>Fields:</strong> ${node.fields.join(', ')}</div>` : ''}
                ${node.quotes && node.quotes.length > 0 ? `<div style="margin-bottom: 8px;"><strong>Quotes:</strong><br>${node.quotes.map(q => `"${q}"`).join('<br>')}</div>` : ''}
                ${node.tags ? `<div style="margin-bottom: 8px;"><strong>Tags:</strong> ${node.tags.join(', ')}</div>` : ''}
                <div style="margin-bottom: 8px;"><strong>Relations:</strong> ${node.relations ? node.relations.length : 0}</div>
                ${node.why ? `<div style="margin-top: 10px; font-size: 11px; color: #a0a0b0;"><strong>Match:</strong> ${node.why.join(', ')}</div>` : ''}
            `;
        }
    }
    
    setupEventHandlers() {
        // Query input handlers
        const queryInput = document.getElementById('query-input');
        const queryButton = document.getElementById('query-button');
        
        queryButton.addEventListener('click', () => {
            const query = queryInput.value.trim();
            if (query) {
                this.executeQuery(query);
            }
        });
        
        queryInput.addEventListener('keypress', (e) => {
            if (e.key === 'Enter') {
                const query = queryInput.value.trim();
                if (query) {
                    this.executeQuery(query);
                }
            }
        });
        
        // Focus input on focus
        queryInput.addEventListener('focus', () => {
            queryInput.style.borderColor = '#00d4aa';
        });
        
        queryInput.addEventListener('blur', () => {
            queryInput.style.borderColor = '#3a3a4e';
        });
        
        // Button hover effects
        queryButton.addEventListener('mouseenter', () => {
            queryButton.style.transform = 'translateY(-1px)';
            queryButton.style.boxShadow = '0 4px 12px rgba(0, 212, 170, 0.3)';
        });
        
        queryButton.addEventListener('mouseleave', () => {
            queryButton.style.transform = 'translateY(0)';
            queryButton.style.boxShadow = 'none';
        });
        
        // Example query buttons
        document.querySelectorAll('.example-query').forEach(btn => {
            btn.addEventListener('mouseenter', () => {
                btn.style.background = '#3a3a4e';
                btn.style.color = '#e0e0e0';
            });
            
            btn.addEventListener('mouseleave', () => {
                btn.style.background = '#2a2a3e';
                btn.style.color = '#c0c0d0';
            });
        });
    }
    
    async loadInitialData() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/status`);
            const status = await response.json();
            
            this.updateStatus(status);
            
            if (status.graph_loaded && status.sample_response) {
                this.displayResults(status.sample_response);
            }
            
        } catch (error) {
            console.error('Error loading initial data:', error);
            this.updateStatus({
                status: 'error',
                message: 'Failed to connect to constellation service'
            });
        }
    }
    
    async executeQuery(query) {
        if (this.isLoading) return;
        
        this.isLoading = true;
        this.currentQuery = query;
        
        // Update UI state
        document.getElementById('query-input').value = query;
        document.getElementById('loading-overlay').style.display = 'flex';
        
        try {
            const response = await fetch(`${this.apiBaseUrl}/query`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    query: query,
                    session_id: 'constellation_ui'
                })
            });
            
            if (!response.ok) {
                throw new Error(`Query failed: ${response.status}`);
            }
            
            const result = await response.json();
            this.displayResults(result);
            
            // Add to query history
            this.queryHistory.unshift({
                query,
                timestamp: new Date(),
                result
            });
            
            // Limit history size
            if (this.queryHistory.length > 10) {
                this.queryHistory = this.queryHistory.slice(0, 10);
            }
            
        } catch (error) {
            console.error('Query execution error:', error);
            this.displayError(`Query execution failed: ${error.message}`);
        } finally {
            this.isLoading = false;
            document.getElementById('loading-overlay').style.display = 'none';
        }
    }
    
    displayResults(result) {
        console.log('Displaying results:', result);
        
        // Update current data
        this.currentData = result.result;
        
        // Update traces
        this.displayTraces(result.traces || []);
        
        // Update notes
        this.displayNotes(result.notes || '');
        
        // Update graph visualization
        this.updateGraph(result.result, result.view);
        
        // Update results sidebar
        this.displayResultsList(result.result);
    }
    
    displayTraces(traces) {
        this.tracesContent.html('')
            .append('h4')
            .text('Query Traces')
            .style('color', '#00d4aa')
            .style('font-size', '14px')
            .style('margin', '0 0 10px 0');
        
        const tracesList = this.tracesContent.append('ul')
            .style('margin', '0')
            .style('padding', '0 0 0 20px')
            .style('font-size', '11px')
            .style('color', '#a0a0b0');
        
        traces.forEach(trace => {
            tracesList.append('li')
                .text(trace)
                .style('margin-bottom', '4px');
        });
    }
    
    displayNotes(notes) {
        this.notesContent.html('')
            .append('h4')
            .text('Analysis Notes')
            .style('color', '#00d4aa')
            .style('font-size', '14px')
            .style('margin', '0 0 10px 0');
        
        this.notesContent
            .append('div')
            .text(notes)
            .style('font-size', '12px')
            .style('color', '#c0c0d0')
            .style('line-height', '1.4')
            .style('background', '#2a2a3e')
            .style('padding', '10px')
            .style('border-radius', '6px');
    }
    
    displayResultsList(results) {
        this.resultsContent.html('')
            .append('h4')
            .text('Found Results')
            .style('color', '#00d4aa')
            .style('font-size', '14px')
            .style('margin', '0 0 10px 0');
        
        // Display people results
        if (results.people && results.people.length > 0) {
            const peopleSection = this.resultsContent
                .append('div')
                .style('margin-bottom', '15px');
            
            peopleSection.append('h5')
                .text(`People (${results.people.length})`)
                .style('color', '#4fc3f7')
                .style('font-size', '12px')
                .style('margin', '0 0 8px 0');
            
            const peopleList = peopleSection.append('ul')
                .style('margin', '0')
                .style('padding', '0 0 0 15px')
                .style('font-size', '11px');
            
            results.people.forEach(person => {
                const item = peopleList.append('li')
                    .style('margin-bottom', '4px')
                    .style('cursor', 'pointer')
                    .on('click', () => this.focusOnNode(person.id));
                
                item.append('span')
                    .text(person.name)
                    .style('color', '#e0e0e0');
                
                if (person.archetypes && person.archetypes.length > 0) {
                    item.append('span')
                        .text(` (${person.archetypes.join(', ')})`)
                        .style('color', '#00d4aa');
                }
            });
        }
        
        // Display events results
        if (results.events && results.events.length > 0) {
            const eventsSection = this.resultsContent
                .append('div')
                .style('margin-bottom', '15px');
            
            eventsSection.append('h5')
                .text(`Events (${results.events.length})`)
                .style('color', '#ffa726')
                .style('font-size', '12px')
                .style('margin', '0 0 8px 0');
            
            const eventsList = eventsSection.append('ul')
                .style('margin', '0')
                .style('padding', '0 0 0 15px')
                .style('font-size', '11px');
            
            results.events.forEach(event => {
                const item = eventsList.append('li')
                    .style('margin-bottom', '4px')
                    .style('cursor', 'pointer')
                    .on('click', () => this.focusOnNode(event.id));
                
                item.append('span')
                    .text(event.type)
                    .style('color', '#e0e0e0');
                
                item.append('span')
                    .text(` (Impact: ${(event.impact * 100).toFixed(0)}%)`)
                    .style('color', '#ffa726');
            });
        }
    }
    
    updateGraph(results, viewHints) {
        const nodes = [];
        const links = [];
        
        // Add people as nodes
        results.people?.forEach(person => {
            nodes.push({
                id: person.id,
                name: person.name,
                type: 'person',
                group: 'person',
                ...person
            });
        });
        
        // Add events as nodes
        results.events?.forEach(event => {
            nodes.push({
                id: event.id,
                name: event.type,
                type: 'event',
                group: 'event',
                ...event
            });
        });
        
        // Create links from relations
        results.people?.forEach(person => {
            if (person.relations) {
                person.relations.forEach(relation => {
                    links.push({
                        source: person.id,
                        target: relation.to,
                        type: relation.type,
                        intensity: relation.intensity || 0.5,
                        value: relation.intensity * 10
                    });
                });
            }
        });
        
        // Create links from event participants
        results.events?.forEach(event => {
            if (event.participants) {
                event.participants.forEach(participantId => {
                    links.push({
                        source: event.id,
                        target: participantId,
                        type: 'participates',
                        intensity: event.impact || 0.5,
                        value: (event.impact || 0.5) * 10
                    });
                });
            }
        });
        
        // Update graph data
        this.graph.graphData({ nodes, links });
        
        // Apply view hints if provided
        if (viewHints?.focus && viewHints.focus.length > 0) {
            setTimeout(() => {
                const focusNodeId = viewHints.focus[0].replace('person:', '');
                this.focusOnNode(focusNodeId);
            }, 1000);
        }
    }
    
    focusOnNode(nodeId) {
        const node = this.graph.graphData().nodes.find(n => n.id === nodeId);
        if (node) {
            this.graph.centerAt(node.x, node.y, 1000);
            this.graph.zoom(1.5, 1000);
            this.showNodeDetails(node);
        }
    }
    
    updateStatus(status) {
        const statusHtml = `
            <div style="margin-bottom: 8px;">
                <strong>Status:</strong> 
                <span style="color: ${status.status === 'active' ? '#00d4aa' : '#ff4757'};">
                    ${status.status}
                </span>
            </div>
            ${status.statistics ? `
                <div style="margin-bottom: 8px;">
                    <strong>People:</strong> ${status.statistics.people_count}
                </div>
                <div style="margin-bottom: 8px;">
                    <strong>Events:</strong> ${status.statistics.events_count}
                </div>
                <div style="margin-bottom: 8px;">
                    <strong>Relations:</strong> ${status.statistics.total_relations}
                </div>
            ` : ''}
            ${status.message ? `<div style="color: #a0a0b0;">${status.message}</div>` : ''}
        `;
        
        this.statusContent.html(statusHtml);
    }
    
    displayError(message) {
        this.resultsContent.html('')
            .append('div')
            .style('background', '#3e2723')
            .style('color', '#ff4757')
            .style('padding', '15px')
            .style('border-radius', '8px')
            .style('border', '1px solid #ff4757')
            .text(`Error: ${message}`);
    }
}

// Export the class for use in other modules
export default ConstellationNavigator;

// Auto-initialize when DOM is ready
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
        new ConstellationNavigator();
    });
} else {
    new ConstellationNavigator();
}